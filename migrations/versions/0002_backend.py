"""Access assignments and private legal workspace."""
from alembic import op
from legal360.app import Base

revision='0002'
down_revision='0001'
branch_labels=None
depends_on=None
TABLES={'case_members','documents','legal_sources','drafts','intakes','portal_grants'}

def upgrade():
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES: table.create(op.get_bind(),checkfirst=False)

def downgrade():
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES: table.drop(op.get_bind(),checkfirst=False)
