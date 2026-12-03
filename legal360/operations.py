"""Conflict screening, reviewed draft export and internal reminders."""
import io, unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field
from sqlalchemy import ForeignKey, ForeignKeyConstraint, UniqueConstraint, String, Text, BigInteger, select
from sqlalchemy.orm import Mapped, mapped_column, Session
from sqlalchemy.exc import IntegrityError
from .app import Base, User, Case, Client, CaseMember, actor, role, scoped, get_db, uid, now, log, fields, Strict, SessionLocal, case_scope
from .backend import Draft, case_fk, author_fk
from .workspace import Entry

router=APIRouter(prefix='/api')

def normalize(s):
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c)).split())
def normalize_id(s):
    return ''.join(c for c in normalize(s) if c.isalnum())

class Party(Base):
    __tablename__='case_parties'
    __table_args__=(case_fk(),author_fk())
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id:Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id:Mapped[str]=mapped_column(String(36),index=True)
    author_id:Mapped[str]=mapped_column(String(36))
    name:Mapped[str]=mapped_column(String(200))
    identification:Mapped[str]=mapped_column(String(80),default='')
    normalized_name:Mapped[str]=mapped_column(String(400),index=True)
    normalized_id:Mapped[str]=mapped_column(String(160),index=True)
    relation:Mapped[str]=mapped_column(String(30))
    created:Mapped[int]=mapped_column(BigInteger,default=now)

class ConflictReview(Base):
    __tablename__='conflict_reviews'
    __table_args__=(case_fk(),author_fk())
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id:Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id:Mapped[str]=mapped_column(String(36),index=True)
    author_id:Mapped[str]=mapped_column(String(36))
    decision:Mapped[str]=mapped_column(String(30))
    rationale:Mapped[str]=mapped_column(Text)
    created:Mapped[int]=mapped_column(BigInteger,default=now)

class Notification(Base):
    __tablename__='notifications'
    __table_args__=(ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id']),ForeignKeyConstraint(['firm_id','user_id'],['users.firm_id','users.id']),UniqueConstraint('firm_id','user_id','entry_id','event_date','kind'))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id:Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id:Mapped[str]=mapped_column(String(36),index=True)
    user_id:Mapped[str]=mapped_column(String(36),index=True)
    entry_id:Mapped[str]=mapped_column(ForeignKey('case_entries.id'))
    event_date:Mapped[str]=mapped_column(String(10))
    kind:Mapped[str]=mapped_column(String(24))
    created:Mapped[int]=mapped_column(BigInteger,default=now)
    read_at:Mapped[int|None]=mapped_column(BigInteger,nullable=True)

class PartyIn(Strict):
    name:str=Field(min_length=2,max_length=200)
    identification:str=Field(default='',max_length=80)
    relation:Literal['cliente','contraparte','testigo','relacionado','otro']
class ConflictQuery(Strict):
    name:str=Field(default='',max_length=200)
    identification:str=Field(default='',max_length=80)
class ConflictIn(Strict):
    decision:Literal['sin_conflicto_detectado','requiere_revision','conflicto_detectado']
    rationale:str=Field(min_length=10,max_length=10000)

def party_out(p): return fields(p,'id case_id name identification relation created')
@router.post('/cases/{id}/parties',status_code=201)
def add_party(id:str,data:PartyIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    name=normalize(data.name); ident=normalize_id(data.identification)
    if not name or len(name)>400 or len(ident)>160: raise HTTPException(422,'Nombre o identificación inválidos')
    p=Party(firm_id=u.firm_id,case_id=id,author_id=u.id,normalized_name=name,normalized_id=ident,**data.model_dump())
    db.add(p); db.flush(); log(db,u,'party.create',p.id); db.commit(); return party_out(p)
@router.get('/cases/{id}/parties')
def parties(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    return [party_out(p) for p in db.scalars(select(Party).where(Party.firm_id==u.firm_id,Party.case_id==id).order_by(Party.created,Party.id).offset(offset).limit(100))]
@router.post('/conflicts/search')
def conflicts(data:ConflictQuery,u:User=Depends(actor),db:Session=Depends(get_db)):
    # Firm-wide conflict details are restricted to admins, not all lawyers.
    role(u,'admin')
    name=normalize(data.name); ident=normalize_id(data.identification)
    if not name and not ident: raise HTTPException(422,'Indique nombre o identificación')
    conditions=[]
    if name: conditions.append(Party.normalized_name==name)
    if ident: conditions.append(Party.normalized_id==ident)
    from sqlalchemy import or_
    parties=db.scalars(select(Party).where(Party.firm_id==u.firm_id,or_(*conditions)).order_by(Party.id).limit(101)).all()
    # Legacy directory is not normalized in storage. Bound scan and disclose truncation.
    clients=db.scalars(select(Client).where(Client.firm_id==u.firm_id).order_by(Client.id).limit(10001)).all()
    matches=[fields(c,'id name identification') for c in clients[:10000] if (name and normalize(c.name)==name) or (ident and normalize_id(c.identification)==ident)]
    log(db,u,'conflict.search',u.id); db.commit()
    return {'parties':[party_out(p) for p in parties[:100]],'clients':matches[:100],'truncated':len(parties)>100 or len(clients)>10000 or len(matches)>100,'notice':'Coincidencias exactas normalizadas. No descarta conflictos ni reemplaza revisión profesional.'}
@router.post('/cases/{id}/conflict-reviews',status_code=201)
def conflict_review(id:str,data:ConflictIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id)
    x=ConflictReview(firm_id=u.firm_id,case_id=id,author_id=u.id,**data.model_dump())
    db.add(x); db.flush(); log(db,u,'conflict.review',x.id); db.commit(); return fields(x,'id case_id author_id decision rationale created')
@router.get('/cases/{id}/conflict-reviews')
def conflict_reviews(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id)
    return [fields(x,'id case_id author_id decision rationale created') for x in db.scalars(select(ConflictReview).where(ConflictReview.firm_id==u.firm_id,ConflictReview.case_id==id).order_by(ConflictReview.created.desc(),ConflictReview.id).offset(offset).limit(100))]

@router.get('/drafts/{id}/export')
def export(id:str,format:Literal['docx','txt']='docx',u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); d=scoped(db,Draft,u,id)
    if d.status!='revisado' or not d.reviewed_by: raise HTTPException(409,'El escrito requiere revisión antes de exportarse')
    if format=='txt':
        raw=(d.title+'\n\n'+d.body).encode('utf-8'); mime='text/plain; charset=utf-8'
    else:
        from docx import Document
        doc=Document()
        # Strip XML-invalid controls, never interpret client content as markup.
        def clean(s): return ''.join(c for c in s if c in '\t\n\r' or 32<=ord(c)<=0xD7FF or 0xE000<=ord(c)<=0xFFFD or 0x10000<=ord(c)<=0x10FFFF)
        doc.add_heading(clean(d.title),0)
        for line in d.body.splitlines(): doc.add_paragraph(clean(line))
        output=io.BytesIO(); doc.save(output); raw=output.getvalue()
        mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    log(db,u,'draft.export',id); db.commit()
    return Response(raw,media_type=mime,headers={'Content-Disposition':'attachment; filename="escrito.'+format+'"'})

def reminder_once(days=7,today=None):
    today=today or datetime.now(ZoneInfo('America/La_Paz')).date()
    end=(today+timedelta(days=days)).isoformat(); created=0
    with SessionLocal() as db:
        # One notification per recipient/entry/date/kind; safe to rerun.
        entries=db.scalars(select(Entry).where(Entry.status=='pendiente',Entry.kind.in_(['audiencia','plazo','tarea']),Entry.date<=end).order_by(Entry.id)).yield_per(100)
        for e in entries:
            kind='vencido' if e.date<today.isoformat() else 'proximo'
            users=db.scalars(select(User.id).where(User.firm_id==e.firm_id,User.role.in_(['admin','abogado'])))
            member_ids=set(db.scalars(select(CaseMember.user_id).where(CaseMember.firm_id==e.firm_id,CaseMember.case_id==e.case_id)))
            admins=set(db.scalars(select(User.id).where(User.firm_id==e.firm_id,User.role=='admin')))
            for user_id in list(users):
                if user_id not in admins and user_id not in member_ids: continue
                try:
                    with db.begin_nested():
                        db.add(Notification(firm_id=e.firm_id,case_id=e.case_id,user_id=user_id,entry_id=e.id,event_date=e.date,kind=kind)); db.flush()
                    created+=1
                except IntegrityError: pass
        db.commit()
    return created

@router.get('/notifications')
def notifications(offset:int=Query(0,ge=0),unread:bool=False,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    q=case_scope(select(Notification,Entry).join(Entry,(Entry.id==Notification.entry_id)&(Entry.firm_id==Notification.firm_id)&(Entry.case_id==Notification.case_id)).where(Notification.firm_id==u.firm_id,Notification.user_id==u.id,Entry.status=='pendiente',Entry.date==Notification.event_date),u,Notification.case_id)
    if unread: q=q.where(Notification.read_at.is_(None))
    return [dict(fields(n,'id case_id entry_id event_date kind created read_at'),title=e.title) for n,e in db.execute(q.order_by(Notification.created.desc(),Notification.id).offset(offset).limit(100))]
@router.patch('/notifications/{id}/read')
def mark_read(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); n=scoped(db,Notification,u,id)
    if n.user_id!=u.id: raise HTTPException(404,'Registro no encontrado')
    n.read_at=n.read_at or now(); db.commit(); return {'ok':True}
