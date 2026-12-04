"""Database migrations: run them, or check that the schema is current.

`python -m app.migrate` upgrades the configured database to head (use it as a deploy step).

Concurrency: on PostgreSQL the migration transaction first takes a transaction-scoped advisory lock
(alembic/env.py). Several serverless instances starting at once therefore queue up: the first one migrates,
the others wait, then find the schema already at head and do nothing. The lock is released automatically at
commit or rollback, also through a transaction-mode pooler such as Supabase port 6543. SQLite is unaffected.
"""
from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory

from .config import BACKEND_DIR
from .db import engine

# Arbitrary constant shared by every instance of this app ("HCR1" in ASCII). Fits PostgreSQL's bigint.
MIGRATION_LOCK_KEY = 0x48435231


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


def upgrade() -> None:
    command.upgrade(alembic_config(), "head")


def schema_problem() -> str | None:
    """None when the database is at the latest revision, otherwise a short reason. Never includes the URL."""
    heads = set(ScriptDirectory.from_config(alembic_config()).get_heads())
    with engine.connect() as conn:
        current = set(MigrationContext.configure(conn).get_current_heads())
    if current == heads:
        return None
    if not current:
        return "The database has no schema yet. Run `python -m app.migrate`, or set RUN_MIGRATIONS_ON_STARTUP=true."
    return ("The database schema is not at the latest revision. "
            "Run `python -m app.migrate`, or set RUN_MIGRATIONS_ON_STARTUP=true.")


def main() -> None:
    upgrade()
    print("Database is at the latest revision.")


if __name__ == "__main__":
    main()
