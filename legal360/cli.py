import argparse, getpass, re
from sqlalchemy import select
from .app import Base, engine, SessionLocal, Firm, User, ph

def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='action',required=True); s.add_parser('init-db'); c=s.add_parser('create-firm'); c.add_argument('--slug',required=True); c.add_argument('--name',required=True); c.add_argument('--email',required=True); c.add_argument('--admin',required=True); a=p.parse_args()
    if a.action=='init-db': Base.metadata.create_all(engine); print('Base inicializada'); return
    if not re.fullmatch(r'[a-z0-9-]{2,80}',a.slug) or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',a.email) or not (2<=len(a.name)<=160 and 2<=len(a.admin)<=160 and len(a.email)<=254): p.error('Datos inválidos')
    pw=getpass.getpass('Contraseña (12 caracteres mínimo): ')
    if not 12<=len(pw)<=256 or pw!=getpass.getpass('Repite contraseña: '): p.error('Contraseña inválida o no coincide')
    with SessionLocal() as db:
        if db.scalar(select(Firm).where(Firm.slug==a.slug)): p.error('Organización existente')
        f=Firm(slug=a.slug,name=a.name); db.add(f); db.flush(); db.add(User(firm_id=f.id,name=a.admin,email=a.email.lower(),password=ph.hash(pw),role='admin')); db.commit()
    print('Organización creada')
if __name__=='__main__': main()
