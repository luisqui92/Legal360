from datetime import date
from io import BytesIO
from tests.helpers import login, create_case
from docx import Document

def test_conflict_screening(ctx):
    a,b,lawyer=login(ctx),login(ctx,'dos'),login(ctx,role='abogado')
    case=create_case(ctx,a)
    p={'name':'María Ejemplo','identification':'TEST-123','relation':'contraparte'}
    r=ctx.post('/api/cases/'+case+'/parties',headers=a,json=p); assert r.status_code==201,r.text
    assert ctx.get('/api/cases/'+case+'/parties',headers=b).status_code==404
    q={'name':'maria ejemplo'}
    assert len(ctx.post('/api/conflicts/search',headers=a,json=q).json()['parties'])==1
    assert ctx.post('/api/conflicts/search',headers=b,json=q).json()['parties']==[]
    assert ctx.post('/api/conflicts/search',headers=lawyer,json=q).status_code==403
    r=ctx.post('/api/cases/'+case+'/conflict-reviews',headers=a,json={'decision':'requiere_revision','rationale':'Coincidencia que requiere revisión'}); assert r.status_code==201
    assert ctx.get('/api/cases/'+case+'/conflict-reviews',headers=b).status_code==404

def test_draft_export(ctx):
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    r=ctx.post('/api/cases/'+case+'/drafts',headers=a,json={'title':'Escrito piloto','body':'Párrafo de prueba'}); assert r.status_code==201
    did=r.json()['id']; path='/api/drafts/'+did+'/export'
    assert ctx.get(path,headers=a).status_code==409
    assert ctx.patch('/api/drafts/'+did+'/status',headers=a,json={'status':'revisado'}).status_code==200
    assert ctx.get(path,headers=b).status_code==404
    r=ctx.get(path,headers=a); assert r.status_code==200
    assert 'Párrafo de prueba' in [p.text for p in Document(BytesIO(r.content)).paragraphs]
    assert ctx.get(path,headers=a,params={'format':'txt'}).content.decode().endswith('Párrafo de prueba')

def test_reminders(ctx):
    from legal360.operations import reminder_once
    a,b,lawyer=login(ctx),login(ctx,'dos'),login(ctx,role='abogado')
    case=create_case(ctx,a)
    r=ctx.post('/api/entries',headers=a,json={'case_id':case,'kind':'audiencia','title':'Audiencia interna','date':'2026-12-05'}); assert r.status_code==201
    eid=r.json()['id']
    reminder_once(today=date(2026,12,2))
    items=[x for x in ctx.get('/api/notifications',headers=a).json() if x['entry_id']==eid]; assert len(items)==1
    assert reminder_once(today=date(2026,12,2))==0
    assert not any(x['entry_id']==eid for x in ctx.get('/api/notifications',headers=b).json())
    assert not any(x['entry_id']==eid for x in ctx.get('/api/notifications',headers=lawyer).json())
    assert ctx.patch('/api/notifications/'+items[0]['id']+'/read',headers=b).status_code==404
    assert ctx.patch('/api/notifications/'+items[0]['id']+'/read',headers=a).status_code==200
    assert not any(x['entry_id']==eid for x in ctx.get('/api/notifications',headers=a,params={'unread':True}).json())
