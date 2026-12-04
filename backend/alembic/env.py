from alembic import context

from app import models  # noqa: F401  (register tables)
from app.db import Base, engine
from app.migrate import MIGRATION_LOCK_KEY

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=str(engine.url), target_metadata=target_metadata, literal_binds=True, render_as_batch=True
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            if connection.dialect.name == "postgresql":
                # Serialises concurrent starters. Held until this transaction ends, and taken before Alembic
                # reads or creates alembic_version, so a second starter sees the finished result.
                context.execute(f"SELECT pg_advisory_xact_lock({int(MIGRATION_LOCK_KEY)})")
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
