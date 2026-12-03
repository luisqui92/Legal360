"""Conflict screening and internal notifications."""
from alembic import op
from legal360.app import Base
revision='0004'
down_revision='0003'
branch_labels=None
depends_on=None
TABLES={'case_parties','conflict_reviews','notifications'}
def upgrade():
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES: table.create(op.get_bind(),checkfirst=False)
def downgrade():
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES: table.drop(op.get_bind(),checkfirst=False)
