"""Persistent extraction queue."""
from alembic import op
from legal360.app import Base
revision='0003'
down_revision='0002'
branch_labels=None
depends_on=None
def upgrade():
    Base.metadata.tables['processing_jobs'].create(op.get_bind(),checkfirst=False)
def downgrade():
    Base.metadata.tables['processing_jobs'].drop(op.get_bind(),checkfirst=False)
