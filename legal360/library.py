"""Curated legal corpus with immutable text versions and explicit human publication."""
import hashlib
from datetime import date, datetime
from zoneinfo import ZoneInfo
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, HttpUrl
from sqlalchemy import ForeignKey, ForeignKeyConstraint, UniqueConstraint, String, Text, BigInteger, select, update
from sqlalchemy.orm import Mapped, mapped_column, Session
from sqlalchemy.exc import IntegrityError
from .app import Base, User, actor, role, scoped, get_db, uid, now, log, fields, Strict
from .backend import LegalSource

router=APIRouter(prefix='/api/library')
DIRECTORY=[
    {'id':'gaceta','name':'Gaceta Oficial del Estado Plurinacional','url':'https://www.gacetaoficialdebolivia.gob.bo/normas/busquedaAvanzada','kind':'normativa'},
    {'id':'tcp','name':'Tribunal Constitucional Plurinacional','url':'https://tcpbolivia.bo/buscadores/','kind':'jurisprudencia'},
    {'id':'tsj','name':'Tribunal Supremo de Justicia - Génesis','url':'https://genesis.tsj.bo/','kind':'jurisprudencia'},
]
class LegalVersion(Base):
    __tablename__='legal_versions'
    __table_args__=(UniqueConstraint('firm_id','document_key','version'),ForeignKeyConstraint(['firm_id','author_id'],['users.firm_id','users.id']))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id:Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    author_id:Mapped[str]=mapped_column(String(36))
    document_key:Mapped[str]=mapped_column(String(160),index=True)
    version:Mapped[int]=mapped_column(BigInteger)
    category:Mapped[str]=mapped_column(String(32),index=True)
    title:Mapped[str]=mapped_column(String(240))
    reference:Mapped[str]=mapped_column(String(160))
    article:Mapped[str]=mapped_column(String(120),default='')
    url:Mapped[str]=mapped_column(String(2048))
    publication_date:Mapped[str]=mapped_column(String(10))
    valid_from:Mapped[str|None]=mapped_column(String(10),nullable=True)
    valid_until:Mapped[str|None]=mapped_column(String(10),nullable=True)
    content:Mapped[str]=mapped_column(Text)
    sha256:Mapped[str]=mapped_column(String(64))
    status:Mapped[str]=mapped_column(String(24),default='pendiente',index=True)
    review_note:Mapped[str]=mapped_column(Text,default='')
    reviewed_by:Mapped[str|None]=mapped_column(String(36),nullable=True)
    checked_date:Mapped[str|None]=mapped_column(String(10),nullable=True)
    source_id:Mapped[str|None]=mapped_column(ForeignKey('legal_sources.id'),nullable=True)
    created:Mapped[int]=mapped_column(BigInteger,default=now)
class VersionIn(Strict):
    document_key:str=Field(min_length=2,max_length=160,pattern=r'^[a-zA-Z0-9_.:-]+$')
    version:int=Field(ge=1,le=100000,strict=True)
    category:Literal['constitucion','ley','decreto','codigo','sentencia','auto_supremo','otro']
    title:str=Field(min_length=3,max_length=240)
    reference:str=Field(min_length=1,max_length=160)
    article:str=Field(default='',max_length=120)
    url:HttpUrl
    publication_date:date
    valid_from:date|None=None
    valid_until:date|None=None
    content:str=Field(min_length=10,max_length=40000)
class ReviewIn(Strict):
    action:Literal['publicar','retirar']
    review_note:str=Field(min_length=10,max_length=2000)
    checked_date:date

def today():return datetime.now(ZoneInfo('America/La_Paz')).date()
def out(x):return fields(x,'id document_key version category title reference article url publication_date valid_from valid_until sha256 status review_note checked_date source_id reviewed_by created')
@router.get('/directory')
def directory(u:User=Depends(actor)):
    role(u,'admin','abogado'); return {'portals':DIRECTORY,'notice':'Directorio de portales; no certifica vigencia ni contenido.'}
@router.post('/versions',status_code=201)
def add(data:VersionIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin')
    if data.valid_from and data.valid_until and data.valid_from>data.valid_until: raise HTTPException(422,'Intervalo inválido')
    if len(str(data.url))>2048: raise HTTPException(422,'URL demasiado larga')
    x=LegalVersion(firm_id=u.firm_id,author_id=u.id,sha256=hashlib.sha256(data.content.encode()).hexdigest(),**data.model_dump(mode='json'))
    db.add(x)
    try:
        db.flush(); log(db,u,'library.create',x.id); db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409,'Versión existente')
    return out(x)
@router.get('/versions')
def versions(q:str=Query('',max_length=150),category:str|None=None,as_of:date|None=None,include_pending:bool=False,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    if include_pending: role(u,'admin')
    s=select(LegalVersion).where(LegalVersion.firm_id==u.firm_id)
    if not include_pending:s=s.where(LegalVersion.status=='publicado')
    if category:s=s.where(LegalVersion.category==category)
    if q:s=s.where(LegalVersion.title.icontains(q,autoescape=True)|LegalVersion.reference.icontains(q,autoescape=True)|LegalVersion.article.icontains(q,autoescape=True)|LegalVersion.content.icontains(q,autoescape=True))
    if as_of:
        day=as_of.isoformat()
        s=s.where(LegalVersion.valid_from.is_not(None),LegalVersion.valid_from<=day,(LegalVersion.valid_until.is_(None)| (LegalVersion.valid_until>=day)))
    return [out(x) for x in db.scalars(s.order_by(LegalVersion.created.desc(),LegalVersion.id).offset(offset).limit(50))]
@router.get('/versions/{id}')
def get(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=scoped(db,LegalVersion,u,id)
    if x.status!='publicado' and u.role!='admin':raise HTTPException(404,'Registro no encontrado')
    return dict(out(x),content=x.content)
@router.post('/versions/{id}/review')
def review(id:str,data:ReviewIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); x=scoped(db,LegalVersion,u,id)
    if data.checked_date>today() or data.checked_date<date.fromisoformat(x.publication_date):raise HTTPException(422,'Fecha de revisión inválida')
    if data.action=='publicar':
        if x.status!='pendiente':raise HTTPException(409,'Solo versiones pendientes pueden publicarse')
        if x.valid_until and x.valid_until<today().isoformat():raise HTTPException(422,'Versión histórica: no publicar como fuente activa')
        # Claim transition before creating linked source; concurrent reviewers cannot duplicate it.
        changed=db.execute(update(LegalVersion).where(LegalVersion.id==id,LegalVersion.firm_id==u.firm_id,LegalVersion.status=='pendiente').values(status='publicado'))
        if changed.rowcount!=1:raise HTTPException(409,'Revisión concurrente')
        source=LegalSource(firm_id=u.firm_id,title=x.title,reference=x.reference,url=x.url,checked_date=data.checked_date.isoformat(),status='revisado',excerpt=x.content)
        db.add(source);db.flush();x.source_id=source.id
    else:
        if x.status!='publicado':raise HTTPException(409,'Versión no publicada')
        if x.source_id:
            source=scoped(db,LegalSource,u,x.source_id);source.status='pendiente'
        x.status='retirado'
    x.review_note=data.review_note;x.checked_date=data.checked_date.isoformat();x.reviewed_by=u.id
    log(db,u,'library.'+data.action,id);db.commit();return out(x)
