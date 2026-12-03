def login(c,firm='uno',role='admin'):
    r=c.post('/api/login',json={'firm':firm,'email':role+'@test.local','password':'Demo-password-123'}); assert r.status_code==200; return {'Authorization':'Bearer '+r.json()['token']}
def create_client(c,h):
    r=c.post('/api/clients',headers=h,json={'name':'Cliente de prueba'}); assert r.status_code==201; return r.json()['id']
def payload(cid): return {'title':'Asunto de prueba','client_id':cid,'area':'Civil'}
def create_case(c,h):
    r=c.post('/api/cases',headers=h,json=payload(create_client(c,h))); assert r.status_code==201; return r.json()['id']
