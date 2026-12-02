import os, tempfile
from pathlib import Path
os.environ['DATABASE_URL']='sqlite:///'+str(Path(tempfile.mkdtemp())/'test.db')
from fastapi.testclient import TestClient
from legal360.app import app, Base, engine, SessionLocal, Firm, User, ph, LoginSession, digest
import pytest

@pytest.fixture(scope='session')
def ctx():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        for slug in ['uno','dos']:
            f=Firm(slug=slug,name=slug); db.add(f); db.flush()
            for role in ['admin','abogado','asistente']:
                db.add(User(firm_id=f.id,name=role,email=role+'@test.local',password=ph.hash('Demo-password-123'),role=role))
        db.commit()
    with TestClient(app) as c: yield c

def login(c,firm='uno',role='admin'):
    r=c.post('/api/login',json={'firm':firm,'email':role+'@test.local','password':'Demo-password-123'}); assert r.status_code==200; return {'Authorization':'Bearer '+r.json()['token']}
def create_client(c,h):
    r=c.post('/api/clients',headers=h,json={'name':'Cliente de prueba'}); assert r.status_code==201; return r.json()['id']
def payload(cid): return {'title':'Asunto de prueba','client_id':cid,'area':'Civil'}
def create_case(c,h):
    r=c.post('/api/cases',headers=h,json=payload(create_client(c,h))); assert r.status_code==201; return r.json()['id']
def test_auth(ctx):
    assert ctx.get('/api/clients').status_code==401
    assert ctx.post('/api/login',json={'firm':'uno','email':'admin@test.local','password':'incorrecta'}).status_code==401
    h=login(ctx); assert ctx.post('/api/logout',headers=h).status_code==200; assert ctx.get('/api/clients',headers=h).status_code==401

def test_tenant_isolation(ctx):
    a,b=login(ctx),login(ctx,'dos'); cid=create_client(ctx,a)
    assert cid not in [x['id'] for x in ctx.get('/api/clients',headers=b).json()]
    assert ctx.put('/api/clients/'+cid,headers=b,json={'name':'intruso'}).status_code==404
    assert ctx.post('/api/cases',headers=b,json=payload(cid)).status_code==404
    r=ctx.post('/api/cases',headers=a,json=payload(cid)); assert r.status_code==201; case=r.json()['id']
    assert case not in [x['id'] for x in ctx.get('/api/cases',headers=b).json()]
    assert ctx.get('/api/cases/'+case,headers=b).status_code==404
    assert ctx.put('/api/cases/'+case,headers=b,json=payload(cid)).status_code==404
    other=create_client(ctx,b)
    assert ctx.put('/api/cases/'+case,headers=a,json=payload(other)).status_code==404

def test_roles(ctx):
    a=login(ctx,role='asistente'); l=login(ctx,role='abogado'); cid=create_client(ctx,a)
    assert ctx.get('/api/cases',headers=a).status_code==403
    assert ctx.post('/api/cases',headers=a,json=payload(cid)).status_code==403
    assert ctx.get('/api/users',headers=l).status_code==403
    assert ctx.get('/api/audit',headers=l).status_code==403
    assert ctx.post('/api/cases',headers=l,json=payload(cid)).status_code==201
    assert ctx.get('/api/dashboard',headers=a).json()['cases'] is None

def test_audit_and_user(ctx):
    h=login(ctx); r=ctx.post('/api/users',headers=h,json={'name':'Nuevo profesional','email':'nuevo@test.local','password':'long-password-123','role':'abogado'}); assert r.status_code==201; assert 'password' not in r.json(); assert any(x['action']=='user.create' for x in ctx.get('/api/audit',headers=h).json())

def test_session_hash_and_headers(ctx):
    h=login(ctx); token=h['Authorization'][7:]
    with SessionLocal() as db:
        assert db.get(LoginSession,token) is None; assert db.get(LoginSession,digest(token)) is not None
    r=ctx.get('/'); assert r.status_code==200; assert 'Content-Security-Policy' in r.headers

def test_entries_isolation(ctx):
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    payload={'case_id':case,'kind':'audiencia','title':'Audiencia piloto','date':'2026-12-15'}
    r=ctx.post('/api/entries',headers=a,json=payload); assert r.status_code==201,r.text
    entry=r.json()['id']
    assert ctx.post('/api/entries',headers=b,json=payload).status_code==404
    assert ctx.patch('/api/entries/'+entry,headers=b,json={'status':'completado'}).status_code==404
    assert ctx.get('/api/entries',headers=b,params={'case_id':case}).status_code==404
    assert entry not in [x['id'] for x in ctx.get('/api/entries',headers=b).json()]
    assert ctx.patch('/api/entries/'+entry,headers=a,json={'status':'completado'}).json()['status']=='completado'
    assert ctx.post('/api/entries',headers=a,json={**payload,'date':'2026-02-31'}).status_code==422
    assert ctx.get('/api/entries',headers=login(ctx,role='asistente')).status_code==403

def test_fees_isolation_and_totals(ctx):
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    payload={'case_id':case,'description':'Prueba','date':'2026-12-02','kind':'cargo','amount_centavos':100000}
    assert ctx.post('/api/fees',headers=a,json=payload).status_code==201
    assert ctx.post('/api/fees',headers=a,json={**payload,'kind':'pago','amount_centavos':25000}).status_code==201
    assert ctx.post('/api/fees',headers=a,json={**payload,'amount_centavos':-1}).status_code==422
    assert ctx.post('/api/fees',headers=b,json=payload).status_code==404
    assert ctx.get('/api/fees/summary',headers=b,params={'case_id':case}).status_code==404
    assert ctx.get('/api/fees/summary',headers=a,params={'case_id':case}).json()['receivable']==75000
    assert ctx.get('/api/fees/summary',headers=login(ctx,role='asistente')).status_code==403
