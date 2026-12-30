from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

url = context.config.attributes.get("url")
if url is None or context.is_offline_mode():
    raise RuntimeError("run migrations via `iotnexus db upgrade|downgrade` (online mode, iotn_owner)")

engine = create_engine(url, poolclass=NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
