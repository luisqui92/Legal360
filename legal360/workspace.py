"""Case activity, calendar, tasks and fee ledger. No automatic legal deadline calculation."""
from datetime import date, datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy import ForeignKeyConstraint, ForeignKey, String, Text, BigInteger, select, func
from sqlalchemy.orm import Mapped, mapped_column, Session
from .app import Base, User, Case, actor, role, scoped, get_db, uid, now, log, fields, Strict, case_scope

router=APIRouter(prefix='/api')
class Entry(Base):
    __tablename__='case_entries'
    __table_args__=(ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id']),ForeignKeyConstraint(['firm_id','author_id'],['users.firm_id','users.id']))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    kind: Mapped[str]=mapped_column(String(24),index=True)
    title: Mapped[str]=mapped_column(String(200))
    description: Mapped[str]=mapped_column(Text,default='')
    date: Mapped[str]=mapped_column(String(10),index=True)
    status: Mapped[str]=mapped_column(String(20),default='pendiente')
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class Fee(Base):
    __tablename__='case_fees'
    __table_args__=(ForeignKeyConstraint(['firm_id','case_id'],['cases.firm_id','cases.id']),ForeignKeyConstraint(['firm_id','author_id'],['users.firm_id','users.id']))
    id: Mapped[str]=mapped_column(String(36),primary_key=True,default=uid)
    firm_id: Mapped[str]=mapped_column(ForeignKey('firms.id'),index=True)
    case_id: Mapped[str]=mapped_column(String(36),index=True)
    author_id: Mapped[str]=mapped_column(String(36))
    kind: Mapped[str]=mapped_column(String(20))
    description: Mapped[str]=mapped_column(String(200))
    amount_centavos: Mapped[int]=mapped_column(BigInteger)
    date: Mapped[str]=mapped_column(String(10))
    created: Mapped[int]=mapped_column(BigInteger,default=now)

class EntryIn(Strict):
    case_id: str=Field(min_length=36,max_length=36)
    kind: Literal['actuacion','audiencia','plazo','tarea','prueba']
    title: str=Field(min_length=2,max_length=200)
    description: str=Field(default='',max_length=12000)
    date: date
    status: Literal['pendiente','completado','cancelado']='pendiente'

class EntryStatus(Strict):
    status: Literal['pendiente','completado','cancelado']

class FeeIn(Strict):
    case_id: str=Field(min_length=36,max_length=36)
    kind: Literal['cargo','pago','gasto']
    description: str=Field(min_length=2,max_length=200)
    amount_centavos: int=Field(gt=0,le=100_000_000_000,strict=True)
    date: date

def entry_out(x):
    return fields(x,'id case_id author_id kind title description date status created')
def fee_out(x):
    return fields(x,'id case_id author_id kind description amount_centavos date created')

@router.get('/entries')
def entries(case_id:str|None=None,kind:Literal['actuacion','audiencia','plazo','tarea','prueba']|None=None,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    q=case_scope(select(Entry).where(Entry.firm_id==u.firm_id),u,Entry.case_id)
    if case_id:
        scoped(db,Case,u,case_id)
        q=q.where(Entry.case_id==case_id)
    if kind: q=q.where(Entry.kind==kind)
    return [entry_out(x) for x in db.scalars(q.order_by(Entry.date,Entry.id).offset(offset).limit(100))]
@router.post('/entries',status_code=201)
def create_entry(data:EntryIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,data.case_id)
    x=Entry(firm_id=u.firm_id,author_id=u.id,**data.model_dump(mode='json'))
    db.add(x); db.flush(); log(db,u,'entry.create',x.id); db.commit(); return entry_out(x)
@router.patch('/entries/{id}')
def set_entry_status(id:str,data:EntryStatus,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); x=scoped(db,Entry,u,id)
    x.status=data.status; log(db,u,'entry.status',id); db.commit(); return entry_out(x)
@router.get('/fees')
def fees(case_id:str|None=None,offset:int=Query(0,ge=0),u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    q=case_scope(select(Fee).where(Fee.firm_id==u.firm_id),u,Fee.case_id)
    if case_id:
        scoped(db,Case,u,case_id); q=q.where(Fee.case_id==case_id)
    return [fee_out(x) for x in db.scalars(q.order_by(Fee.date.desc(),Fee.id).offset(offset).limit(100))]
@router.post('/fees',status_code=201)
def create_fee(data:FeeIn,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado'); scoped(db,Case,u,data.case_id)
    x=Fee(firm_id=u.firm_id,author_id=u.id,**data.model_dump(mode='json'))
    db.add(x); db.flush(); log(db,u,'fee.create',x.id); db.commit(); return fee_out(x)
@router.get('/fees/summary')
def fee_summary(case_id:str|None=None,u:User=Depends(actor),db:Session=Depends(get_db)):
    role(u,'admin','abogado')
    q=case_scope(select(Fee.kind,func.sum(Fee.amount_centavos)).where(Fee.firm_id==u.firm_id),u,Fee.case_id)
    if case_id:
        scoped(db,Case,u,case_id); q=q.where(Fee.case_id==case_id)
    totals={'cargo':0,'pago':0,'gasto':0}
    totals.update(dict(db.execute(q.group_by(Fee.kind)).all()))
    return {'currency':'BOB','charged':totals['cargo'],'paid':totals['pago'],'expenses':totals['gasto'],'receivable':totals['cargo']-totals['pago']}
