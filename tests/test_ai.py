from tests.helpers import login, create_case
from cryptography.fernet import Fernet

def setup(ctx,monkeypatch):
    from legal360 import ai_engine
    monkeypatch.setenv('LEGAL360_AI_ENABLED','true')
    monkeypatch.setenv('LEGAL360_AI_PROVIDER','openai')
    monkeypatch.setenv('LEGAL360_AI_MODEL','test-model')
    monkeypatch.setenv('OPENAI_API_KEY','test-only-not-a-real-key')
    monkeypatch.setenv('DOCUMENT_ENCRYPTION_KEY',Fernet.generate_key().decode())
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    r=ctx.post('/api/legal/sources',headers=a,json={'title':'Fuente ficticia','reference':'Ejemplo','url':'https://example.org','checked_date':'2026-12-02','status':'revisado','excerpt':'Texto ficticio para verificar una cita exacta.'})
    assert r.status_code==201
    sid=r.json()['id']
    payload={'task':'memorial','question':'Preparar un borrador ficticio','source_ids':[sid],'external_processing_authorized':True}
    return ai_engine,a,b,case,sid,payload

def response(sid,quote='Texto ficticio para verificar'):
    return {'summary':'Prueba','findings':[{'statement':'Fundamento de prueba','kind':'fundamento','citations':[{'source_id':sid,'quote':quote}]}],'draft':'Escrito ficticio para revisión','missing_information':[]}

def test_ai_gate_and_quota(ctx,monkeypatch):
    engine,a,b,case,sid,p=setup(ctx,monkeypatch)
    path='/api/cases/'+case+'/ai/jobs'
    ctx.put('/api/ai/policy',headers=a,json={'enabled':False,'monthly_requests':1})
    assert ctx.post(path,headers=a,json=p).status_code==403
    assert ctx.put('/api/ai/policy',headers=a,json={'enabled':True,'monthly_requests':1}).status_code==200
    monkeypatch.setenv('LEGAL360_AI_ENABLED','false')
    assert ctx.post(path,headers=a,json=p).status_code==503
    monkeypatch.setenv('LEGAL360_AI_ENABLED','true')
    assert ctx.post(path,headers=a,json={**p,'external_processing_authorized':False}).status_code==422
    assert ctx.post(path,headers=b,json=p).status_code==404
    r=ctx.post(path,headers=a,json=p); assert r.status_code==202,r.text
    jid=r.json()['id']
    assert ctx.post(path,headers=a,json=p).status_code==429
    monkeypatch.setitem(engine.PROVIDERS,'openai',lambda payload,model:(response(sid),100,50))
    assert engine.run_once()
    assert ctx.get('/api/ai/jobs/'+jid,headers=a).json()['state']=='done'
    assert ctx.get('/api/ai/jobs/'+jid+'/result',headers=b).status_code==404
    data=ctx.get('/api/ai/jobs/'+jid+'/result',headers=a).json()
    assert data['status']=='requiere_revision_humana'
    assert data['result']['citation_check']=='exact_excerpt_match_only'
    r=ctx.post('/api/ai/jobs/'+jid+'/draft',headers=a); assert r.status_code==201; assert r.json()['status']=='borrador'
    assert ctx.get('/api/drafts/'+r.json()['id']+'/export',headers=a).status_code==409

def test_ai_rejects_invented_citation(ctx,monkeypatch):
    engine,a,b,case,sid,p=setup(ctx,monkeypatch)
    ctx.put('/api/ai/policy',headers=a,json={'enabled':True,'monthly_requests':20})
    r=ctx.post('/api/cases/'+case+'/ai/jobs',headers=a,json=p); assert r.status_code==202
    jid=r.json()['id']
    monkeypatch.setitem(engine.PROVIDERS,'openai',lambda payload,model:(response(sid,'Cita inventada'),80,40))
    assert engine.run_once()
    assert ctx.get('/api/ai/jobs/'+jid,headers=a).json()['error']=='INVALID_CITATION'
    assert ctx.get('/api/ai/jobs/'+jid+'/result',headers=a).status_code==409

def test_ai_revoked_before_worker(ctx,monkeypatch):
    engine,a,b,case,sid,p=setup(ctx,monkeypatch)
    ctx.put('/api/ai/policy',headers=a,json={'enabled':True,'monthly_requests':20})
    r=ctx.post('/api/cases/'+case+'/ai/jobs',headers=a,json=p); assert r.status_code==202
    jid=r.json()['id']
    ctx.put('/api/ai/policy',headers=a,json={'enabled':False,'monthly_requests':20})
    calls=[]
    monkeypatch.setitem(engine.PROVIDERS,'openai',lambda payload,model:calls.append(1))
    assert engine.run_once()
    assert calls==[]
    assert ctx.get('/api/ai/jobs/'+jid,headers=a).json()['error']=='AUTHORIZATION_CHANGED'
