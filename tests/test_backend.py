from tests.helpers import login, create_case, create_client
from cryptography.fernet import Fernet

def test_case_members(ctx):
    admin, lawyer, other=login(ctx),login(ctx,role='abogado'),login(ctx,'dos')
    case=create_case(ctx,admin)
    user=next(u for u in ctx.get('/api/users',headers=admin).json() if u['email']=='abogado@test.local')
    assert ctx.get('/api/cases/'+case,headers=lawyer).status_code==404
    assert case not in [x['id'] for x in ctx.get('/api/cases',headers=lawyer).json()]
    assert ctx.post('/api/cases/'+case+'/members',headers=other,json={'user_id':user['id']}).status_code==404
    assert ctx.post('/api/cases/'+case+'/members',headers=admin,json={'user_id':user['id']}).status_code==201
    assert ctx.get('/api/cases/'+case,headers=lawyer).status_code==200
    assert ctx.delete('/api/cases/'+case+'/members/'+user['id'],headers=admin).status_code==200
    assert ctx.get('/api/cases/'+case,headers=lawyer).status_code==404

def test_documents(ctx,monkeypatch):
    from legal360.app import SessionLocal
    from legal360.backend import Document
    monkeypatch.setenv('DOCUMENT_ENCRYPTION_KEY',Fernet.generate_key().decode())
    admin, other=login(ctx),login(ctx,'dos')
    case=create_case(ctx,admin); payload=b'%PDF-1.4\nTest fixture'
    path='/api/cases/'+case+'/documents'
    headers={**admin,'Content-Type':'application/pdf'}
    r=ctx.post(path,headers=headers,params={'filename':'prueba.pdf'},content=payload)
    assert r.status_code==201,r.text
    doc=r.json()['id']
    with SessionLocal() as db:
        assert payload not in db.get(Document,doc).encrypted
    assert ctx.get('/api/documents/'+doc+'/download',headers=admin).content==payload
    assert ctx.get('/api/documents/'+doc+'/download',headers=other).status_code==404
    assert ctx.post(path,headers=headers,params={'filename':'../bad.pdf'},content=payload).status_code==422
    assert ctx.post(path,headers=headers,params={'filename':'bad.pdf'},content=b'bad').status_code==422
    assert ctx.post(path,headers=headers,params={'filename':'v2.pdf','previous_id':doc},content=payload).status_code==201
    monkeypatch.delenv('DOCUMENT_ENCRYPTION_KEY')
    assert ctx.get('/api/documents/'+doc+'/download',headers=admin).status_code==503

def test_source_and_draft(ctx):
    a,b=login(ctx),login(ctx,'dos')
    data={'title':'Fuente ficticia','reference':'Ejemplo de prueba','url':'https://example.org/legal','checked_date':'2026-12-02','status':'pendiente','excerpt':'Texto ficticio de prueba'}
    r=ctx.post('/api/legal/sources',headers=a,json=data); assert r.status_code==201,r.text
    sid=r.json()['id']
    assert sid not in [x['id'] for x in ctx.get('/api/legal/sources',headers=a).json()]
    assert ctx.patch('/api/legal/sources/'+sid,headers=a,json={'status':'revisado','checked_date':'2026-12-02'}).status_code==200
    assert sid in [x['id'] for x in ctx.get('/api/legal/sources',headers=a,params={'q':'ficticia'}).json()]
    assert sid not in [x['id'] for x in ctx.get('/api/legal/sources',headers=b).json()]
    case=create_case(ctx,a)
    r=ctx.post('/api/cases/'+case+'/drafts',headers=a,json={'title':'Borrador piloto','body':'Texto de prueba'}); assert r.status_code==201
    did=r.json()['id']
    assert ctx.patch('/api/drafts/'+did+'/status',headers=b,json={'status':'revisado'}).status_code==404
    assert ctx.patch('/api/drafts/'+did+'/status',headers=a,json={'status':'revisado'}).json()['status']=='revisado'
    assert ctx.put('/api/drafts/'+did,headers=a,json={'title':'Nuevo texto','body':'Texto modificado'}).json()['status']=='borrador'

def test_portal(ctx):
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    r=ctx.post('/api/cases/'+case+'/portal',headers=a,json={'public_message':'Trámite en revisión','ttl_hours':1}); assert r.status_code==201
    data=r.json(); h={'Authorization':'Bearer '+data['token']}
    assert set(ctx.get('/api/portal/status',headers=h).json())=={'message','expires'}
    assert ctx.get('/api/cases',headers=h).status_code==401
    assert ctx.delete('/api/portal/grants/'+data['id'],headers=b).status_code==404
    assert ctx.delete('/api/portal/grants/'+data['id'],headers=a).status_code==200
    assert ctx.get('/api/portal/status',headers=h).status_code==401

def test_intake_and_agenda(ctx):
    a,b=login(ctx),login(ctx,'dos'); client=create_client(ctx,a)
    r=ctx.post('/api/intakes',headers=a,json={'client_id':client,'subject':'Consulta','facts':'Relato ficticio','consent_transcription':False}); assert r.status_code==201
    assert r.json()['id'] not in [x['id'] for x in ctx.get('/api/intakes',headers=b).json()]
    assert ctx.post('/api/intakes',headers=b,json={'client_id':client,'subject':'Consulta','facts':'Relato ficticio'}).status_code==404
    case=create_case(ctx,a)
    r=ctx.post('/api/entries',headers=a,json={'case_id':case,'kind':'plazo','title':'Plazo manual','date':'2020-01-01'}); assert r.status_code==201
    assert any(x['id']==r.json()['id'] and x['overdue'] for x in ctx.get('/api/agenda/upcoming',headers=a).json()['items'])
