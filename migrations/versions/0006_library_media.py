"""Legal version catalog and media queue."""
from alembic import op
from legal360.app import Base
revision='0006'
down_revision='0005'
branch_labels=None
depends_on=None
TABLES={'legal_versions','media_jobs'}
def upgrade():
    for table in Base.metadata.sorted_tables:
        if table.name in TABLES: table.create(op.get_bind(),checkfirst=False)
def downgrade():
    for table in reversed(Base.metadata.sorted_tables):
        if table.name in TABLES: table.drop(op.get_bind(),checkfirst=False)
