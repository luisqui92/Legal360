"""Local media processing. All original audio and results encrypted; no external calls."""
import io, os, json, wave, hashlib, subprocess, shutil, tempfile
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import ForeignKey, ForeignKeyConstraint, String, Text, BigInteger, LargeBinary, select, update
from sqlalchemy.orm import Mapped, mapped_column, Session
from .app import Base, User, Case, actor, role, scoped, get_db, uid, now, log, fields, Strict, SessionLocal
from .backend import Document, Intake, cipher, case_fk, author_fk
from .processing import Job
router=APIRouter(prefix='/api')
MAX_AUDIO=20*1024*1024
MAX_PAGES=20
MAX_TEXT=100000

class MediaJob(Base):
    __tablename__='media_jobs'
    __table_args__=(author_fk(),ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id']),ForeignKeyConstraint(['firm_id','document_id'],['documents.firm_id','documents.id']))
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id:Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    author_id:Mapped[str]=mapped_column(String(36))
    case_id:Mapped[str|None]=mapped_column(String(36),nullable=True,index=True)
    document_id:Mapped[str|None]=mapped_column(String(36),nullable=True)
    intake_id:Mapped[str|None]=mapped_column(ForeignKey('intakes.id'),nullable=True,index=True)
    kind:Mapped[str]=mapped_column(String(24))
    state:Mapped[str]=mapped_column(String(24),default='queued',index=True)
    audio:Mapped[bytes|None]=mapped_column(LargeBinary,nullable=True,deferred=True)
    result:Mapped[bytes|None]=mapped_column(LargeBinary,nullable=True,deferred=True)
    corrected:Mapped[bytes|None]=mapped_column(LargeBinary,nullable=True,deferred=True)
    reviewed_by:Mapped[str|None]=mapped_column(String(36),nullable=True)
    extraction_id:Mapped[str|None]=mapped_column(ForeignKey('processing_jobs.id'),nullable=True)
    error:Mapped[str]=mapped_column(String(80),default='')
    created:Mapped[int]=mapped_column(BigInteger,default=now)
    started:Mapped[int|None]=mapped_column(BigInteger,nullable=True)
    finished:Mapped[int|None]=mapped_column(BigInteger,nullable=True)

def out(j):return fields(j,'id case_id document_id intake_id kind state error reviewed_by extraction_id created started finished')
def intake_access(db,u,id):
    x=scoped(db,Intake,u,id)
    if u.role!='admin' and x.author_id!=u.id:raise HTTPException(404,'Registro no encontrado')
    return x
def access(db,u,id):
    j=db.scalar(select(MediaJob).where(MediaJob.id==id,MediaJob.firm_id==u.firm_id))
    if not j:raise HTTPException(404,'Registro no encontrado')
    if j.case_id:scoped(db,Case,u,j.case_id)
    else:intake_access(db,u,j.intake_id)
    return j

@router.post('/documents/{id}/ocr',status_code=202)
def queue_ocr(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); d=scoped(db,Document,u,id);cipher()
    if d.media_type not in ('application/pdf','image/png','image/jpeg'):raise HTTPException(415,'Formato no admitido')
    j=MediaJob(firm_id=u.firm_id,author_id=u.id,case_id=d.case_id,document_id=d.id,kind='ocr')
    db.add(j);db.flush();log(db,u,'ocr.queue',j.id);db.commit();return out(j)

def wave_info(raw):
    with wave.open(io.BytesIO(raw),'rb') as w:
        rate=w.getframerate(); frames=w.getnframes(); channels=w.getnchannels()
        if not 8000<=rate<=48000 or channels not in (1,2) or w.getsampwidth()!=2 or w.getcomptype()!='NONE' or not 0<frames<=rate*1200:raise ValueError('AUDIO_FORMAT')
        if len(w.readframes(frames))!=frames*channels*2:raise ValueError('AUDIO_FORMAT')
        return frames/rate
@router.post('/intakes/{id}/transcribe',status_code=202)
async def queue_audio(id:str,request:Request,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); intake=intake_access(db,u,id)
    if not intake.consent_transcription:raise HTTPException(403,'No hay consentimiento registrado')
    if request.headers.get('content-type','').split(';')[0].lower() not in ('audio/wav','audio/x-wav'):raise HTTPException(415,'Solo WAV PCM')
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>MAX_AUDIO:raise HTTPException(413,'Máximo 20 MiB')
        data.extend(chunk)
    try:wave_info(bytes(data))
    except (wave.Error,EOFError,ValueError):raise HTTPException(422,'WAV inválido o superior a 20 minutos')
    j=MediaJob(firm_id=u.firm_id,author_id=u.id,intake_id=id,kind='audio',audio=cipher().encrypt(bytes(data)))
    db.add(j);db.flush();log(db,u,'audio.queue',j.id);db.commit();return out(j)
@router.post('/intakes/{id}/revoke-transcription')
def revoke(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=intake_access(db,u,id);x.consent_transcription=False
    db.execute(update(MediaJob).where(MediaJob.firm_id==u.firm_id,MediaJob.intake_id==id,MediaJob.state=='queued').values(state='cancelled',audio=None,finished=now()))
    log(db,u,'audio.revoke',id);db.commit();return {'ok':True}
@router.get('/media/jobs/{id}')
def get_job(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado');return out(access(db,u,id))
@router.get('/cases/{id}/media')
def case_media(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado');scoped(db,Case,u,id)
    return [out(j) for j in db.scalars(select(MediaJob).where(MediaJob.firm_id==u.firm_id,MediaJob.case_id==id).order_by(MediaJob.created.desc(),MediaJob.id).offset(offset).limit(100))]
@router.get('/intakes/{id}/media')
def intake_media(id:str,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado');intake_access(db,u,id)
    return [out(j) for j in db.scalars(select(MediaJob).where(MediaJob.firm_id==u.firm_id,MediaJob.intake_id==id).order_by(MediaJob.created.desc(),MediaJob.id).offset(offset).limit(100))]
@router.get('/media/jobs/{id}/result')
def result(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado');j=access(db,u,id)
    if j.state not in ('done','reviewed') or j.result is None:raise HTTPException(409,'Resultado no disponible')
    if j.intake_id and not intake_access(db,u,j.intake_id).consent_transcription:raise HTTPException(403,'Consentimiento revocado')
    raw=json.loads(cipher().decrypt(j.result))
    correction=json.loads(cipher().decrypt(j.corrected)) if j.corrected else None
    log(db,u,'media.read',id);db.commit()
    return {'original':raw,'correction':correction,'reviewed':j.state=='reviewed'}
class PageCorrection(Strict):
    page:int=Field(ge=1,le=MAX_PAGES)
    text:str=Field(max_length=MAX_TEXT)
class Review(Strict):
    pages:list[PageCorrection]=Field(default_factory=list,max_length=MAX_PAGES)
    transcript:str=Field(default='',max_length=MAX_TEXT)
@router.post('/media/jobs/{id}/review')
def review(id:str,data:Review,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado');j=access(db,u,id)
    if j.state!='done' or not j.result:raise HTTPException(409,'Solo resultados pendientes de revisión')
    raw=json.loads(cipher().decrypt(j.result))
    if j.kind=='ocr':
        pages=[p.model_dump() for p in data.pages]
        if data.transcript or [p['page'] for p in pages]!=[p['page'] for p in raw['pages']] or sum(len(p['text']) for p in pages)>MAX_TEXT:raise HTTPException(422,'Corrija todas las páginas en orden')
        correction={'pages':pages,'requires_ocr':False,'empty_pages':[p['page'] for p in pages if not p['text'].strip()],'reviewed_ocr':True}
    else:
        if data.pages or not data.transcript.strip():raise HTTPException(422,'Transcripción corregida requerida')
        if not intake_access(db,u,j.intake_id).consent_transcription:raise HTTPException(403,'Consentimiento revocado')
        correction={'transcript':data.transcript}
    encrypted=cipher().encrypt(json.dumps(correction,ensure_ascii=False).encode())
    claim=db.execute(update(MediaJob).where(MediaJob.id==id,MediaJob.firm_id==u.firm_id,MediaJob.state=='done').values(state='reviewed'))
    if claim.rowcount!=1:raise HTTPException(409,'Revisión concurrente')
    j.corrected=encrypted;j.reviewed_by=u.id
    if j.kind=='ocr':
        extraction=Job(firm_id=j.firm_id,case_id=j.case_id,document_id=j.document_id,author_id=u.id,state='done',result=encrypted,finished=now())
        db.add(extraction);db.flush();j.extraction_id=extraction.id
    log(db,u,'media.review',id);db.commit();return out(j)

def command(args,timeout=35):
    subprocess.run(args,check=True,timeout=timeout,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def ocr_local(raw,mime):
    if os.getenv('LEGAL360_LOCAL_OCR')!='true' or not shutil.which('tesseract'):raise ValueError('OCR_DISABLED')
    with tempfile.TemporaryDirectory(prefix='legal360-') as tmp:
        folder=Path(tmp); images=[]
        if mime=='application/pdf':
            from pypdf import PdfReader
            reader=PdfReader(io.BytesIO(raw))
            if reader.is_encrypted or not 1<=len(reader.pages)<=MAX_PAGES:raise ValueError('PAGE_LIMIT')
            if not shutil.which('pdftoppm'):raise ValueError('OCR_DISABLED')
            source=folder/'input.pdf';source.write_bytes(raw)
            for n in range(1,len(reader.pages)+1):
                target=folder/f'page-{n}'
                command(['pdftoppm','-f',str(n),'-l',str(n),'-scale-to','2600','-singlefile','-png',str(source),str(target)])
                images.append(target.with_suffix('.png'))
        else:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as img:
                if img.width*img.height>12000000:raise ValueError('IMAGE_LIMIT')
                img.thumbnail((2600,2600)); target=folder/'page-1.png';img.convert('RGB').save(target);images.append(target)
        pages=[];total=0
        for n,image in enumerate(images,1):
            target=folder/f'text-{n}'
            command(['tesseract',str(image),str(target),'-l','spa','--psm','3'])
            textfile=target.with_suffix('.txt')
            if textfile.stat().st_size>MAX_TEXT*4:raise ValueError('TEXT_LIMIT')
            text=textfile.read_text(encoding='utf-8');total+=len(text)
            if total>MAX_TEXT:raise ValueError('TEXT_LIMIT')
            pages.append({'page':n,'text':text})
        return {'pages':pages,'engine':'tesseract','requires_review':True}
def audio_local(raw):
    model_path=os.getenv('LEGAL360_WHISPER_MODEL','')
    if os.getenv('LEGAL360_LOCAL_AUDIO')!='true' or not model_path or not Path(model_path).is_dir():raise ValueError('AUDIO_DISABLED')
    from faster_whisper import WhisperModel
    with tempfile.TemporaryDirectory(prefix='legal360-audio-') as tmp:
        p=Path(tmp)/'input.wav';p.write_bytes(raw)
        model=WhisperModel(model_path,device='cpu',compute_type='int8',local_files_only=True)
        segments,_=model.transcribe(str(p),language='es',beam_size=3,vad_filter=True)
        items=[];total=0
        for s in segments:
            total+=len(s.text)
            if total>MAX_TEXT or len(items)>=5000:raise ValueError('TEXT_LIMIT')
            items.append({'start':round(s.start,2),'end':round(s.end,2),'text':s.text.strip()})
        return {'segments':items,'engine':'faster-whisper','requires_review':True}
OCR=ocr_local
AUDIO=audio_local
def run_once():
    with SessionLocal() as db:
        id=db.scalar(select(MediaJob.id).where(MediaJob.state=='queued').order_by(MediaJob.created,MediaJob.id).limit(1))
        if not id:return False
        claim=db.execute(update(MediaJob).where(MediaJob.id==id,MediaJob.state=='queued').values(state='running',started=now()));db.commit()
        if claim.rowcount!=1:return False
    with SessionLocal() as db:
        j=db.get(MediaJob,id)
        try:
            u=db.get(User,j.author_id)
            if not u or u.firm_id!=j.firm_id or u.role not in ('admin','abogado'):raise ValueError('AUTHORIZATION_CHANGED')
            access(db,u,id)
            if j.kind=='ocr':
                d=scoped(db,Document,u,j.document_id)
                if d.case_id!=j.case_id:raise ValueError('AUTHORIZATION_CHANGED')
                raw=cipher().decrypt(d.encrypted)
                if hashlib.sha256(raw).hexdigest()!=d.sha256:raise ValueError('INTEGRITY')
                output=OCR(raw,d.media_type)
            else:
                intake=intake_access(db,u,j.intake_id)
                if not intake.consent_transcription:raise ValueError('CONSENT_REVOKED')
                raw=cipher().decrypt(j.audio);wave_info(raw);output=AUDIO(raw)
                db.refresh(intake)
                if not intake.consent_transcription:raise ValueError('CONSENT_REVOKED')
            j.result=cipher().encrypt(json.dumps(output,ensure_ascii=False).encode());j.state='done'
        except Exception as e:
            j.state='failed';j.error=str(e) if isinstance(e,ValueError) and str(e) in {'AUTHORIZATION_CHANGED','CONSENT_REVOKED','OCR_DISABLED','AUDIO_DISABLED','PAGE_LIMIT','IMAGE_LIMIT','TEXT_LIMIT','INTEGRITY','AUDIO_FORMAT'} else 'MEDIA_FAILED'
        j.audio=None;j.finished=now();db.commit()
    return True
