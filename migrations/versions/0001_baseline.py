"""Baseline v0.2. Existing pilot schemas must be checked before stamping."""
from alembic import op
from legal360.app import Base

revision='0001'
down_revision=None
branch_labels=None
depends_on=None
TABLES={'firms','users','sessions','clients','cases','audit','case_entries','case_fees'}

def upgrade():
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES: table.create(op.get_bind(),checkfirst=False)

def downgrade():
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES: table.drop(op.get_bind(),checkfirst=False)
