"""Private document, legal research, intake and case access API."""
import hashlib, os, secrets, io
from datetime import date, timedelta
from zoneinfo import ZoneInfo
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Header, Response
from pydantic import Field, HttpUrl
from sqlalchemy import ForeignKey, ForeignKeyConstraint, UniqueConstraint, String, Text, BigInteger, LargeBinary, select, func, delete
from sqlalchemy.orm import Mapped, mapped_column, Session
from sqlalchemy.exc import IntegrityError
from cryptography.fernet import Fernet, InvalidToken
from .app import Base, User, Case, Client, CaseMember, actor, role, scoped, get_db, uid, now, log, fields, Strict, case_scope, digest
from .workspace import Entry, Fee

router=APIRouter(prefix='/api')
MAX_DOC=10*1024*1024
def case_fk(): return ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id'])
def author_fk(): return ForeignKeyConstraint(['firm_id','author_id'],['users.firm_id','users.id'])
class Document(Base):
    __tablename__='documents'
    __table_args__=(case_fk(),author_fk(),UniqueConstraint('firm_id','id'),ForeignKeyConstraint(['firm_id','previous_id'],['documents.firm_id','documents.id']))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    filename: Mapped[str]=mapped_column(String(200))
    media_type: Mapped[str]=mapped_column(String(80))
    sha256: Mapped[str]=mapped_column(String(64))
    size: Mapped[int]=mapped_column(BigInteger)
    encrypted: Mapped[bytes]=mapped_column(LargeBinary,deferred=True)
    previous_id: Mapped[str|None]=mapped_column(String(36),nullable=True)
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class LegalSource(Base):
    __tablename__='legal_sources'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    title: Mapped[str]=mapped_column(String(240))
    reference: Mapped[str]=mapped_column(String(160))
    url: Mapped[str]=mapped_column(String(2048))
    checked_date: Mapped[str]=mapped_column(String(10))
    status: Mapped[str]=mapped_column(String(24))
    excerpt: Mapped[str]=mapped_column(Text)
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class Draft(Base):
    __tablename__='drafts'
    __table_args__=(case_fk(),author_fk())
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    title: Mapped[str]=mapped_column(String(200))
    body: Mapped[str]=mapped_column(Text)
    status: Mapped[str]=mapped_column(String(24),default='borrador')
    reviewed_by: Mapped[str|None]=mapped_column(String(36),nullable=True)
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class Intake(Base):
    __tablename__='intakes'
    __table_args__=(ForeignKeyConstraint(['firm_id','client_id'],['clients.firm_id','clients.id']),author_fk())
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    client_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    subject: Mapped[str]=mapped_column(String(200))
    facts: Mapped[str]=mapped_column(Text)
    consent_transcription: Mapped[bool]=mapped_column(default=False)
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class PortalGrant(Base):
    __tablename__='portal_grants'
    __table_args__=(case_fk(),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    token_hash: Mapped[str]=mapped_column(String(64),unique=True)
    public_message: Mapped[str]=mapped_column(Text)
    expires: Mapped[int]=mapped_column(BigInteger)
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class MemberIn(Strict):
    user_id:str=Field(min_length=36,max_length=36)
@router.get('/cases/{id}/members')
def members(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id)
    return [fields(x,'id name email role') for x in db.scalars(select(User).join(CaseMember,(User.id==CaseMember.user_id)&(User.firm_id==CaseMember.firm_id)).where(CaseMember.firm_id==u.firm_id,CaseMember.case_id==id))]
@router.post('/cases/{id}/members',status_code=201)
def grant(id:str,data:MemberIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id); member=scoped(db,User,u,data.user_id)
    if member.role!='abogado': raise HTTPException(422,'Solo abogados requieren asignación')
    key=(u.firm_id,id,member.id)
    if not db.get(CaseMember,key):
        db.add(CaseMember(firm_id=u.firm_id,case_id=id,user_id=member.id)); log(db,u,'case.grant',id)
        try: db.commit()
        except IntegrityError: db.rollback(); raise HTTPException(409,'Asignación concurrente')
    return {'ok':True}
@router.delete('/cases/{id}/members/{user_id}')
def revoke(id:str,user_id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id)
    db.execute(delete(CaseMember).where(CaseMember.firm_id==u.firm_id,CaseMember.case_id==id,CaseMember.user_id==user_id)); log(db,u,'case.revoke',id); db.commit(); return {'ok':True}

def cipher():
    key=os.getenv('DOCUMENT_ENCRYPTION_KEY')
    if not key: raise HTTPException(503,'Almacenamiento documental no configurado')
    try: return Fernet(key.encode())
    except (ValueError,TypeError): raise HTTPException(503,'Clave documental inválida')
def doc_out(x): return fields(x,'id case_id filename media_type sha256 size previous_id created')
@router.get('/cases/{id}/documents')
def documents(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    return [doc_out(x) for x in db.scalars(select(Document).where(Document.firm_id==u.firm_id,Document.case_id==id).order_by(Document.created.desc(),Document.id).offset(offset).limit(100))]
@router.post('/cases/{id}/documents',status_code=201)
async def upload(id:str,request:Request,filename:str=Query(min_length=1,max_length=200),previous_id:str|None=None,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    if previous_id:
        previous=scoped(db,Document,u,previous_id)
        if previous.case_id!=id: raise HTTPException(404,'Documento no encontrado')
    if any(c in filename for c in '/\\\r\n\x00') or filename in ('.','..'): raise HTTPException(422,'Nombre inválido')
    mime=request.headers.get('content-type','').split(';')[0].lower()
    signatures={'application/pdf':b'%PDF-','image/png':b'\x89PNG\r\n\x1a\n','image/jpeg':b'\xff\xd8\xff'}
    if mime not in signatures: raise HTTPException(415,'Solo PDF, PNG y JPEG')
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>MAX_DOC: raise HTTPException(413,'Máximo 10 MiB')
        data.extend(chunk)
    if not data.startswith(signatures[mime]): raise HTTPException(422,'Formato inválido')
    raw=bytes(data); x=Document(firm_id=u.firm_id,case_id=id,author_id=u.id,filename=filename,media_type=mime,sha256=hashlib.sha256(raw).hexdigest(),size=len(raw),encrypted=cipher().encrypt(raw),previous_id=previous_id)
    db.add(x); db.flush(); log(db,u,'document.upload',x.id); db.commit(); return doc_out(x)
@router.get('/documents/{id}/download')
def download(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=scoped(db,Document,u,id)
    try: raw=cipher().decrypt(x.encrypted)
    except InvalidToken: raise HTTPException(503,'No se pudo descifrar')
    if hashlib.sha256(raw).hexdigest()!=x.sha256: raise HTTPException(500,'Integridad inválida')
    log(db,u,'document.download',id); db.commit()
    return Response(raw,media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename="documento.'+{'application/pdf':'pdf','image/png':'png','image/jpeg':'jpg'}[x.media_type]+'"'})

class SourceIn(Strict):
    title:str=Field(min_length=3,max_length=240)
    reference:str=Field(min_length=1,max_length=160)
    url:HttpUrl
    checked_date:date
    status:Literal['revisado','pendiente','derogado']
    excerpt:str=Field(min_length=10,max_length=40000)
@router.post('/legal/sources',status_code=201)
def add_source(data:SourceIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); x=LegalSource(firm_id=u.firm_id,**data.model_dump(mode='json'))
    db.add(x); db.flush(); log(db,u,'source.create',x.id); db.commit(); return fields(x,'id title reference url checked_date status')
@router.get('/legal/sources')
def search_sources(q:str=Query('',max_length=200),offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    s=select(LegalSource).where(LegalSource.firm_id==u.firm_id,LegalSource.status=='revisado')
    if q: s=s.where(LegalSource.title.icontains(q,autoescape=True)|LegalSource.reference.icontains(q,autoescape=True)|LegalSource.excerpt.icontains(q,autoescape=True))
    return [fields(x,'id title reference url checked_date status excerpt') for x in db.scalars(s.order_by(LegalSource.created.desc(),LegalSource.id).offset(offset).limit(20))]
class SourceStatus(Strict):
    status:Literal['revisado','pendiente','derogado']
    checked_date:date
@router.patch('/legal/sources/{id}')
def source_status(id:str,data:SourceStatus,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); x=scoped(db,LegalSource,u,id); x.status=data.status; x.checked_date=data.checked_date.isoformat(); log(db,u,'source.status',id); db.commit(); return fields(x,'id status checked_date')

class DraftIn(Strict):
    title:str=Field(min_length=3,max_length=200)
    body:str=Field(min_length=3,max_length=80000)
class DraftStatus(Strict):
    status:Literal['revisado','borrador']
def draft_out(x): return fields(x,'id case_id title body status reviewed_by created')
@router.get('/cases/{id}/drafts')
def drafts(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    return [draft_out(x) for x in db.scalars(select(Draft).where(Draft.firm_id==u.firm_id,Draft.case_id==id).order_by(Draft.created.desc(),Draft.id).offset(offset).limit(30))]
@router.post('/cases/{id}/drafts',status_code=201)
def add_draft(id:str,data:DraftIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    x=Draft(firm_id=u.firm_id,case_id=id,author_id=u.id,**data.model_dump()); db.add(x); db.flush(); log(db,u,'draft.create',x.id); db.commit(); return draft_out(x)
@router.put('/drafts/{id}')
def edit_draft(id:str,data:DraftIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=scoped(db,Draft,u,id)
    x.title=data.title; x.body=data.body; x.status='borrador'; x.reviewed_by=None
    log(db,u,'draft.update',id); db.commit(); return draft_out(x)
@router.patch('/drafts/{id}/status')
def review_draft(id:str,data:DraftStatus,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=scoped(db,Draft,u,id)
    x.status=data.status; x.reviewed_by=u.id if data.status=='revisado' else None
    log(db,u,'draft.review',id); db.commit(); return draft_out(x)

class IntakeIn(Strict):
    client_id:str=Field(min_length=36,max_length=36)
    subject:str=Field(min_length=2,max_length=200)
    facts:str=Field(min_length=2,max_length=30000)
    consent_transcription:bool=False
@router.post('/intakes',status_code=201)
def intake(data:IntakeIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Client,u,data.client_id)
    x=Intake(firm_id=u.firm_id,author_id=u.id,**data.model_dump()); db.add(x); db.flush(); log(db,u,'intake.create',x.id); db.commit(); return fields(x,'id client_id subject facts consent_transcription created')
@router.get('/intakes')
def intakes(offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); q=select(Intake).where(Intake.firm_id==u.firm_id)
    if u.role!='admin': q=q.where(Intake.author_id==u.id)
    return [fields(x,'id client_id subject facts consent_transcription created') for x in db.scalars(q.order_by(Intake.created.desc(),Intake.id).offset(offset).limit(100))]
@router.get('/agenda/upcoming')
def upcoming(days:int=Query(7,ge=0,le=90),offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    today=datetime.now(ZoneInfo('America/La_Paz')).date(); end=today+timedelta(days=days)
    q=case_scope(select(Entry).where(Entry.firm_id==u.firm_id,Entry.kind.in_(['audiencia','plazo','tarea']),Entry.status=='pendiente',Entry.date<=end.isoformat()),u,Entry.case_id)
    return {'timezone':'America/La_Paz','manual_dates':True,'items':[dict(fields(x,'id case_id title kind date'),overdue=x.date<today.isoformat()) for x in db.scalars(q.order_by(Entry.date,Entry.id).offset(offset).limit(100))]}

class PortalIn(Strict):
    public_message:str=Field(min_length=1,max_length=2000)
    ttl_hours:int=Field(default=24,ge=1,le=168)
@router.post('/cases/{id}/portal',status_code=201)
def portal_grant(id:str,data:PortalIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); scoped(db,Case,u,id)
    token=secrets.token_urlsafe(32); x=PortalGrant(firm_id=u.firm_id,case_id=id,token_hash=digest(token),public_message=data.public_message,expires=now()+data.ttl_hours*3600)
    db.add(x); db.flush(); log(db,u,'portal.grant',x.id); db.commit(); return {'id':x.id,'token':token,'expires':x.expires}
@router.delete('/portal/grants/{id}')
def portal_revoke(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); x=scoped(db,PortalGrant,u,id); db.delete(x); log(db,u,'portal.revoke',id); db.commit(); return {'ok':True}
@router.get('/portal/status')
def portal_status(authorization:str|None=Header(default=None),db:Session=Depends(get_db)):
    if not authorization or not authorization.startswith('Bearer ') or len(authorization)>256: raise HTTPException(401,'Acceso inválido')
    x=db.scalar(select(PortalGrant).where(PortalGrant.token_hash==digest(authorization[7:]),PortalGrant.expires>now()))
    if not x: raise HTTPException(401,'Acceso inválido')
    return {'message':x.public_message,'expires':x.expires}
