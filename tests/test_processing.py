from tests.test_api import ctx, login, create_case
from cryptography.fernet import Fernet
from pypdf import PdfWriter
from io import BytesIO

def test_processing(ctx,monkeypatch):
    from legal360.processing import run_once
    monkeypatch.setenv('DOCUMENT_ENCRYPTION_KEY',Fernet.generate_key().decode())
    a,b=login(ctx),login(ctx,'dos')
    case=create_case(ctx,a)
    writer=PdfWriter(); writer.add_blank_page(width=72,height=72)
    out=BytesIO(); writer.write(out)
    r=ctx.post('/api/cases/'+case+'/documents',headers={**a,'Content-Type':'application/pdf'},params={'filename':'blank.pdf'},content=out.getvalue())
    assert r.status_code==201,r.text
    doc=r.json()['id']
    assert ctx.post('/api/documents/'+doc+'/extract',headers=b).status_code==404
    r=ctx.post('/api/documents/'+doc+'/extract',headers=a); assert r.status_code==202
    jid=r.json()['id']
    assert ctx.get('/api/jobs/'+jid+'/result',headers=a).status_code==409
    assert run_once()
    assert ctx.get('/api/jobs/'+jid,headers=a).json()['state']=='done'
    assert ctx.get('/api/jobs/'+jid+'/result',headers=b).status_code==404
    assert ctx.get('/api/jobs/'+jid+'/result',headers=a).json()['requires_ocr'] is True

def test_research_packet(ctx):
    a,b=login(ctx),login(ctx,'dos'); case=create_case(ctx,a)
    source={'title':'Ejemplo ficticio','reference':'Prueba','url':'https://example.org','checked_date':'2026-12-02','status':'revisado','excerpt':'Texto ficticio para la prueba'}
    r=ctx.post('/api/legal/sources',headers=a,json=source); assert r.status_code==201
    p={'question':'Consulta de ejemplo','source_ids':[r.json()['id']]}
    assert ctx.post('/api/cases/'+case+'/research-packet',headers=b,json=p).status_code==404
    r=ctx.post('/api/cases/'+case+'/research-packet',headers=a,json=p); assert r.status_code==200; assert r.json()['status']=='material_para_revision'
