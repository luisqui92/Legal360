"""Opt-in AI policies, quotas and jobs."""
from alembic import op
from legal360.app import Base
revision='0005'
down_revision='0004'
branch_labels=None
depends_on=None
TABLES={'ai_policies','ai_usage','ai_jobs'}
def upgrade():
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES: table.create(op.get_bind(),checkfirst=False)
def downgrade():
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES: table.drop(op.get_bind(),checkfirst=False)
