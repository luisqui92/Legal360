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

