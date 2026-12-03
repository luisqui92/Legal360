import io,wave
from tests.helpers import login,create_case,create_client
from cryptography.fernet import Fernet

def test_library(ctx):
    a,b=login(ctx),login(ctx,'dos')
    assert len(ctx.get('/api/library/directory',headers=a).json()['portals'])==3
    p={'document_key':'fixture-art-1','version':1,'category':'ley','title':'Norma ficticia para pruebas','reference':'Fixture','article':'1','url':'https://example.org','publication_date':'2020-01-01','valid_from':'2020-01-01','content':'Texto ficticio de prueba, no es legislación.'}
    r=ctx.post('/api/library/versions',headers=a,json=p);assert r.status_code==201,r.text
    id=r.json()['id']
    assert ctx.post('/api/library/versions',headers=a,json=p).status_code==409
    assert ctx.get('/api/library/versions/'+id,headers=b).status_code==404
    assert id not in [x['id'] for x in ctx.get('/api/library/versions',headers=a).json()]
    r=ctx.post('/api/library/versions/'+id+'/review',headers=a,json={'action':'publicar','review_note':'Revisión ficticia de prueba','checked_date':'2020-02-01'});assert r.status_code==200,r.text
    sid=r.json()['source_id'];assert sid
    assert sid in [x['id'] for x in ctx.get('/api/legal/sources',headers=a,params={'q':'Norma ficticia'}).json()]
    assert ctx.post('/api/library/versions/'+id+'/review',headers=a,json={'action':'retirar','review_note':'Retirada ficticia de prueba','checked_date':'2020-02-01'}).status_code==200
    assert sid not in [x['id'] for x in ctx.get('/api/legal/sources',headers=a,params={'q':'Norma ficticia'}).json()]

def test_ocr_review(ctx,monkeypatch):
    from legal360 import media
    monkeypatch.setenv('DOCUMENT_ENCRYPTION_KEY',Fernet.generate_key().decode())
    a,b=login(ctx),login(ctx,'dos');case=create_case(ctx,a)
    r=ctx.post('/api/cases/'+case+'/documents',headers={**a,'Content-Type':'image/png'},params={'filename':'scan.png'},content=b'\x89PNG\r\n\x1a\nfixture');assert r.status_code==201
    doc=r.json()['id'];r=ctx.post('/api/documents/'+doc+'/ocr',headers=a);assert r.status_code==202
    id=r.json()['id'];assert ctx.get('/api/media/jobs/'+id,headers=b).status_code==404
    monkeypatch.setattr(media,'OCR',lambda raw,mime:{'pages':[{'page':1,'text':'Texto OCR ficticio'}]})
    assert media.run_once()
    assert ctx.get('/api/media/jobs/'+id+'/result',headers=a).json()['reviewed'] is False
    assert ctx.post('/api/media/jobs/'+id+'/review',headers=a,json={'pages':[{'page':2,'text':'incorrecto'}]}).status_code==422
    r=ctx.post('/api/media/jobs/'+id+'/review',headers=a,json={'pages':[{'page':1,'text':'Texto corregido'}]});assert r.status_code==200,r.text
    eid=r.json()['extraction_id']
    assert ctx.get('/api/jobs/'+eid+'/result',headers=a).json()['pages'][0]['text']=='Texto corregido'
    assert ctx.get('/api/jobs/'+eid+'/result',headers=b).status_code==404

def wav():
    out=io.BytesIO()
    with wave.open(out,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\x00\x00'*800)
    return out.getvalue()

def test_audio_consent(ctx,monkeypatch):
    from legal360 import media
    monkeypatch.setenv('DOCUMENT_ENCRYPTION_KEY',Fernet.generate_key().decode())
    a,b=login(ctx),login(ctx,'dos');client=create_client(ctx,a)
    p={'client_id':client,'subject':'Consulta ficticia','facts':'Hechos de prueba','consent_transcription':False}
    r=ctx.post('/api/intakes',headers=a,json=p);assert r.status_code==201
    id=r.json()['id'];h={**a,'Content-Type':'audio/wav'}
    assert ctx.post('/api/intakes/'+id+'/transcribe',headers=h,content=wav()).status_code==403
    r=ctx.post('/api/intakes',headers=a,json={**p,'consent_transcription':True});assert r.status_code==201
    id=r.json()['id'];url='/api/intakes/'+id+'/transcribe'
    assert ctx.post(url,headers=h,content=b'bad').status_code==422
    r=ctx.post(url,headers=h,content=wav());assert r.status_code==202
    jid=r.json()['id'];assert ctx.get('/api/media/jobs/'+jid,headers=b).status_code==404
    monkeypatch.setattr(media,'AUDIO',lambda raw:{'segments':[{'start':0,'end':1,'text':'Audio ficticio'}]})
    assert media.run_once()
    r=ctx.post('/api/media/jobs/'+jid+'/review',headers=a,json={'transcript':'Consulta corregida'});assert r.status_code==200,r.text
    assert ctx.get('/api/media/jobs/'+jid+'/result',headers=a).json()['correction']['transcript']=='Consulta corregida'
    r=ctx.post(url,headers=h,content=wav());assert r.status_code==202
    queued=r.json()['id'];assert ctx.post('/api/intakes/'+id+'/revoke-transcription',headers=a).status_code==200
    assert ctx.get('/api/media/jobs/'+queued,headers=a).json()['state']=='cancelled'
    assert ctx.get('/api/media/jobs/'+jid+'/result',headers=a).status_code==403
