import re
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _make_engine():
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    if settings.storage_backend == "local":
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
    url = settings.effective_database_url
    parsed = make_url(url)
    kwargs: dict = {}
    if parsed.get_backend_name() == "sqlite":
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        connect_args: dict = {}
        # Supabase transaction pooler (port 6543) does not support prepared statements.
        if parsed.port == 6543:
            connect_args["prepare_threshold"] = None
        if settings.db_schema:
            if not _SCHEMA_RE.match(settings.db_schema):
                raise ValueError("DB_SCHEMA must be a lowercase identifier")
            connect_args["options"] = f"-csearch_path={settings.db_schema}"
        kwargs.update(connect_args=connect_args, pool_pre_ping=True, pool_size=5, max_overflow=5, pool_recycle=300)
    eng = create_engine(url, **kwargs)
    if parsed.get_backend_name() == "sqlite":

        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _):
            # SQLite-only settings. PostgreSQL enforces foreign keys natively.
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return eng


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
