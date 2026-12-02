"""Persistent document-processing queue and source-grounded research preparation.
Worker runs independently of API; no external transmission of documents.
"""
import io, json, hashlib, os, secrets
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field
from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text, BigInteger, LargeBinary, select, update
from sqlalchemy.orm import Mapped, mapped_column, Session
from .app import Base, User, Case, actor, role, scoped, get_db, uid, now, log, fields, Strict, SessionLocal, case_scope
from .backend import Document, LegalSource, cipher, case_fk, author_fk

router=APIRouter(prefix='/api')
class Job(Base):
    __tablename__='processing_jobs'
    __table_args__=(case_fk(),author_fk(),ForeignKeyConstraint(['firm_id','document_id'],['documents.firm_id','documents.id']))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    document_id: Mapped[str]=mapped_column(String(36))
    state: Mapped[str]=mapped_column(String(20),default='queued',index=True)
    result: Mapped[bytes|None]=mapped_column(LargeBinary,nullable=True,deferred=True)
    error: Mapped[str]=mapped_column(String(80),default='')
    created: Mapped[int]=mapped_column(BigInteger,default=now)
    started: Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    finished: Mapped[int|None]=mapped_column(BigInteger,nullable=True)

def job_out(x): return fields(x,'id case_id document_id state error created started finished')
@router.post('/documents/{id}/extract',status_code=202)
def enqueue(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); d=scoped(db,Document,u,id)
    if d.media_type!='application/pdf': raise HTTPException(422,'Esta versión extrae texto de PDF; OCR de imágenes pendiente')
    cipher()
    j=Job(firm_id=u.firm_id,case_id=d.case_id,document_id=d.id,author_id=u.id)
    db.add(j); db.flush(); log(db,u,'processing.enqueue',j.id); db.commit(); return job_out(j)
@router.get('/cases/{id}/jobs')
def jobs(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    return [job_out(j) for j in db.scalars(select(Job).where(Job.firm_id==u.firm_id,Job.case_id==id).order_by(Job.created.desc(),Job.id).offset(offset).limit(100))]
@router.get('/jobs/{id}')
def job(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); j=scoped(db,Job,u,id); return job_out(j)
@router.get('/jobs/{id}/result')
def result(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); j=scoped(db,Job,u,id)
    if j.state!='done' or j.result is None: raise HTTPException(409,'Resultado no disponible')
    data=json.loads(cipher().decrypt(j.result)); log(db,u,'processing.read',j.id); db.commit(); return data

def extract(raw):
    from pypdf import PdfReader
    reader=PdfReader(io.BytesIO(raw))
    if reader.is_encrypted: raise ValueError('PDF_ENCRYPTED')
    if len(reader.pages)>100: raise ValueError('PAGE_LIMIT')
    pages=[]; total=0
    for index,page in enumerate(reader.pages,1):
        text=page.extract_text() or ''
        total+=len(text)
        if total>300000: raise ValueError('TEXT_LIMIT')
        pages.append({'page':index,'text':text})
    return {'pages':pages,'requires_ocr':not any(p['text'].strip() for p in pages),'empty_pages':[p['page'] for p in pages if not p['text'].strip()]}

def run_once():
    # Compare-and-set claim prevents two workers from processing the same queue entry.
    with SessionLocal() as db:
        candidate=db.scalar(select(Job.id).where(Job.state=='queued').order_by(Job.created,Job.id).limit(1))
        if not candidate: return False
        claimed=db.execute(update(Job).where(Job.id==candidate,Job.state=='queued').values(state='running',started=now()))
        db.commit()
        if claimed.rowcount!=1: return False
    with SessionLocal() as db:
        j=db.get(Job,candidate)
        try:
            d=db.scalar(select(Document).where(Document.id==j.document_id,Document.firm_id==j.firm_id,Document.case_id==j.case_id))
            if d is None: raise ValueError('DOCUMENT_NOT_FOUND')
            raw=cipher().decrypt(d.encrypted)
            if hashlib.sha256(raw).hexdigest()!=d.sha256: raise ValueError('INTEGRITY')
            data=extract(raw)
            j.result=cipher().encrypt(json.dumps(data,ensure_ascii=False).encode()); j.state='done'
        except Exception as e:
            # Never store parser exception text, which could contain document contents.
            j.state='failed'; j.error=str(e) if isinstance(e,ValueError) and str(e) in {'PDF_ENCRYPTED','PAGE_LIMIT','TEXT_LIMIT','DOCUMENT_NOT_FOUND','INTEGRITY'} else 'PROCESSING_FAILED'
        j.finished=now(); db.commit()
    return True

class PacketIn(Strict):
    question:str=Field(min_length=5,max_length=2000)
    source_ids:list[str]=Field(min_length=1,max_length=10)
    facts:str=Field(default='',max_length=12000)
@router.post('/cases/{id}/research-packet')
def packet(id:str,data:PacketIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,id)
    if len(set(data.source_ids))!=len(data.source_ids): raise HTTPException(422,'Fuentes repetidas')
    sources=[]
    for sid in data.source_ids:
        s=scoped(db,LegalSource,u,sid)
        if s.status!='revisado': raise HTTPException(422,'Fuente no revisada')
        sources.append(fields(s,'id title reference url checked_date excerpt'))
    log(db,u,'research.prepare',id); db.commit()
    return {'case_id':id,'question':data.question,'facts':data.facts,'sources':sources,'status':'material_para_revision','notice':'No es un análisis jurídico generado. Las fuentes fueron marcadas por el despacho; comprobar vigencia y pertinencia.'}

if __name__=='__main__':
    # Use python -m legal360.worker instead (avoids duplicate model imports).
    raise SystemExit('Ejecuta python -m legal360.worker')
