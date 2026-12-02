from alembic import context
from legal360.app import Base, engine

target_metadata = Base.metadata

def run():
    if context.is_offline_mode():
        raise RuntimeError('Ejecuta migraciones con conexión a la base de datos.')
    with engine.connect() as connection:
        context.configure(connection=connection,target_metadata=target_metadata,compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
run()
