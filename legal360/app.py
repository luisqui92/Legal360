import os, secrets, hashlib, time, uuid
from pathlib import Path
from typing import Literal, Annotated
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import create_engine, ForeignKey, ForeignKeyConstraint, UniqueConstraint, String, Text, Integer, BigInteger, select, func, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session
from sqlalchemy.exc import IntegrityError
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

class Base(DeclarativeBase): pass

def uid(): return str(uuid.uuid4())
def now(): return int(time.time())
class Firm(Base):
    __tablename__='firms'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    slug: Mapped[str]=mapped_column(String(80),unique=True)
    name: Mapped[str]=mapped_column(String(160))
class User(Base):
    __tablename__='users'
    __table_args__=(UniqueConstraint('firm_id','email'), UniqueConstraint('firm_id','id'))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    name: Mapped[str]=mapped_column(String(160))
    email: Mapped[str]=mapped_column(String(254))
    password: Mapped[str]=mapped_column(Text)
    role: Mapped[str]=mapped_column(String(20))
class LoginSession(Base):
    __tablename__='sessions'
    token_hash: Mapped[str]=mapped_column(String(64),primary_key=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    expires: Mapped[int]=mapped_column(BigInteger)
class Client(Base):
    __tablename__='clients'
    __table_args__=(UniqueConstraint('firm_id','id'),)
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    name: Mapped[str]=mapped_column(String(160))
    identification: Mapped[str]=mapped_column(String(80),default='')
    phone: Mapped[str]=mapped_column(String(80),default='')
    email: Mapped[str]=mapped_column(String(254),default='')
    created: Mapped[int]=mapped_column(BigInteger,default=now)
class Case(Base):
    __tablename__='cases'
    __table_args__=(ForeignKeyConstraint(['firm_id','client_id'],['clients.firm_id','clients.id']),UniqueConstraint('firm_id','id'))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    client_id: Mapped[str]=mapped_column(String(36),index=True)
    title: Mapped[str]=mapped_column(String(200))
    area: Mapped[str]=mapped_column(String(80))
    reference: Mapped[str]=mapped_column(String(100),default='')
    status: Mapped[str]=mapped_column(String(30),default='abierto')
    notes: Mapped[str]=mapped_column(Text,default='')
    created: Mapped[int]=mapped_column(BigInteger,default=now)
class CaseMember(Base):
    __tablename__='case_members'
    __table_args__=(ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id']),ForeignKeyConstraint(['firm_id','user_id'],['users.firm_id','users.id']))
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),primary_key=True)
    case_id: Mapped[str]=mapped_column(String(36),primary_key=True)
    user_id: Mapped[str]=mapped_column(String(36),primary_key=True)
class Audit(Base):
    __tablename__='audit'
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    user_id: Mapped[str]=mapped_column(ForeignKey('users.id'))
    action: Mapped[str]=mapped_column(String(80))
    target: Mapped[str]=mapped_column(String(36))
    created: Mapped[int]=mapped_column(BigInteger,default=now)

DB=os.getenv('DATABASE_URL','sqlite:///./legal360.db')
engine=create_engine(DB, pool_pre_ping=True, **({'connect_args':{'check_same_thread':False}} if DB.startswith('sqlite') else {}))
if DB.startswith('sqlite'):
    @event.listens_for(engine,'connect')
    def fk(conn, _): conn.execute('PRAGMA foreign_keys=ON')
SessionLocal=sessionmaker(engine,expire_on_commit=False)
ph=PasswordHasher()
dummy=ph.hash(secrets.token_hex(32))
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def get_db():
    with SessionLocal() as db: yield db

def actor(authorization: str|None=Header(default=None), db:Session=Depends(get_db)):
    if not authorization or not authorization.startswith('Bearer ') or len(authorization)>256: raise HTTPException(401,'Inicia sesión')
    s=db.get(LoginSession,digest(authorization[7:]))
    if not s or s.expires<=now(): raise HTTPException(401,'Sesión vencida')
    u=db.get(User,s.user_id)
    if not u: raise HTTPException(401,'Inicia sesión')
    return u

def role(u,*roles):
    if u.role not in roles: raise HTTPException(403,'Acceso no autorizado')
def case_ids(u):
    return select(CaseMember.case_id).where(CaseMember.firm_id==u.firm_id,CaseMember.user_id==u.id)
def case_scope(q,u,column):
    return q if u.role=='admin' else q.where(column.in_(case_ids(u)))
def scoped(db,model,u,id):
    item=db.scalar(select(model).where(model.id==id,model.firm_id==u.firm_id))
    if not item: raise HTTPException(404,'Registro no encontrado')
    if u.role!='admin' and (model is Case or hasattr(item,'case_id')):
        cid=item.id if model is Case else item.case_id
        if not db.get(CaseMember,(u.firm_id,cid,u.id)): raise HTTPException(404,'Registro no encontrado')
    return item

def log(db,u,action,target): db.add(Audit(firm_id=u.firm_id,user_id=u.id,action=action,target=target))
def fields(obj,names): return {k:getattr(obj,k) for k in names.split()}
def client_out(c): return fields(c,'id name identification phone email created')
def case_out(c): return fields(c,'id client_id title area reference status notes created')
def user_out(u): return fields(u,'id name email role')

class Strict(BaseModel):
    model_config={'extra':'forbid','str_strip_whitespace':True}
class Login(Strict):
    firm: str=Field(min_length=1,max_length=80)
    email: str=Field(min_length=3,max_length=254)
    password: Annotated[str, StringConstraints(strip_whitespace=False,min_length=1,max_length=256)]
class UserIn(Strict):
    name: str=Field(min_length=2,max_length=160)
    email: str=Field(min_length=3,max_length=254,pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: Annotated[str, StringConstraints(strip_whitespace=False,min_length=12,max_length=256)]
    role: Literal['admin','abogado','asistente']
class ClientIn(Strict):
    name: str=Field(min_length=2,max_length=160)
    identification: str=Field(default='',max_length=80)
    phone: str=Field(default='',max_length=80)
    email: str=Field(default='',max_length=254)
class CaseIn(Strict):
    title: str=Field(min_length=3,max_length=200)
    client_id: str=Field(min_length=36,max_length=36)
    area: str=Field(min_length=2,max_length=80)
    reference: str=Field(default='',max_length=100)
    status: Literal['abierto','en_proceso','cerrado']='abierto'
    notes: str=Field(default='',max_length=12000)

app=FastAPI(title='LEGAL 360',version='0.6.0',docs_url=None,redoc_url=None,openapi_url=None)
static=Path(__file__).parent/'static'
app.mount('/static',StaticFiles(directory=static),name='static')
@app.middleware('http')
async def security_headers(request,call_next):
    response=await call_next(request)
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response
@app.get('/')
def home(): return FileResponse(static/'index.html')
@app.get('/health')
def health(db:Session=Depends(get_db)):
    db.execute(select(1)); return {'status':'ok'}
@app.post('/api/login')
def login(data:Login,db:Session=Depends(get_db)):
    u=db.scalar(select(User).join(Firm).where(Firm.slug==data.firm.lower(),User.email==data.email.lower()))
    try: valid=ph.verify(u.password if u else dummy,data.password)
    except VerificationError: valid=False
    if not u or not valid: raise HTTPException(401,'Credenciales incorrectas')
    token=secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=digest(token),user_id=u.id,expires=now()+8*3600))
    log(db,u,'login',u.id); db.commit()
    return {'token':token,'user':user_out(u),'firm':db.get(Firm,u.firm_id).name}
@app.post('/api/logout')
def logout(authorization:str=Header(),u:User=Depends(actor),db:Session=Depends(get_db)):
    s=db.get(LoginSession,digest(authorization[7:])); db.delete(s); log(db,u,'logout',u.id); db.commit(); return {'ok':True}
@app.get('/api/dashboard')
def dashboard(u:User=Depends(actor),db:Session=Depends(get_db)):
    def count(model,*conditions):
        q=select(func.count()).select_from(model).where(model.firm_id==u.firm_id,*conditions)
        return db.scalar(case_scope(q,u,Case.id) if model is Case else q)
    return {'clients':count(Client),'cases':count(Case) if u.role!='asistente' else None,'open':count(Case,Case.status!='cerrado') if u.role!='asistente' else None,'users':count(User) if u.role=='admin' else None}
@app.get('/api/clients')
def clients(offset:int=0, u:User=Depends(actor),db:Session=Depends(get_db)):
    if offset<0: raise HTTPException(422,'Desplazamiento inválido')
    return [client_out(c) for c in db.scalars(select(Client).where(Client.firm_id==u.firm_id).order_by(Client.created.desc(),Client.id).offset(offset).limit(100))]
@app.post('/api/clients',status_code=201)
def add_client(data:ClientIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    c=Client(firm_id=u.firm_id,**data.model_dump()); db.add(c); db.flush(); log(db,u,'client.create',c.id); db.commit(); return client_out(c)
@app.put('/api/clients/{id}')
def edit_client(id:str,data:ClientIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    c=scoped(db,Client,u,id)
    for k,v in data.model_dump().items(): setattr(c,k,v)
    log(db,u,'client.update',id); db.commit(); return client_out(c)
@app.get('/api/cases')
def cases(offset:int=0,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    if offset<0: raise HTTPException(422,'Desplazamiento inválido')
    return [fields(c,'id client_id title area reference status created') for c in db.scalars(case_scope(select(Case).where(Case.firm_id==u.firm_id),u,Case.id).order_by(Case.created.desc(),Case.id).offset(offset).limit(100))]
@app.post('/api/cases',status_code=201)
def add_case(data:CaseIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Client,u,data.client_id)
    c=Case(firm_id=u.firm_id,**data.model_dump()); db.add(c); db.flush(); db.add(CaseMember(firm_id=u.firm_id,case_id=c.id,user_id=u.id)); log(db,u,'case.create',c.id); db.commit(); return case_out(c)
@app.get('/api/cases/{id}')
def get_case(id:str,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); c=scoped(db,Case,u,id); log(db,u,'case.read',id); db.commit(); return case_out(c)
@app.put('/api/cases/{id}')
def edit_case(id:str,data:CaseIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); c=scoped(db,Case,u,id); scoped(db,Client,u,data.client_id)
    for k,v in data.model_dump().items(): setattr(c,k,v)
    log(db,u,'case.update',id); db.commit(); return case_out(c)
@app.get('/api/users')
def users(u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); return [user_out(x) for x in db.scalars(select(User).where(User.firm_id==u.firm_id).order_by(User.name).limit(100))]
@app.post('/api/users',status_code=201)
def add_user(data:UserIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); email=data.email.lower()
    x=User(firm_id=u.firm_id,name=data.name,email=email,password=ph.hash(data.password),role=data.role); db.add(x)
    try: db.flush(); log(db,u,'user.create',x.id); db.commit()
    except IntegrityError: db.rollback(); raise HTTPException(409,'Correo ya registrado')
    return user_out(x)
@app.get('/api/audit')
def audit(u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin'); return [fields(a,'id user_id action target created') for a in db.scalars(select(Audit).where(Audit.firm_id==u.firm_id).order_by(Audit.created.desc()).limit(100))]

from .workspace import router as workspace_router
app.include_router(workspace_router)

from .backend import router as backend_router
app.include_router(backend_router)

from .processing import router as processing_router
app.include_router(processing_router)

from .operations import router as operations_router
app.include_router(operations_router)

from .ai_engine import router as ai_router
app.include_router(ai_router)

from .library import router as library_router
from .media import router as media_router
app.include_router(library_router)
app.include_router(media_router)
