import os
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


def running_on_vercel() -> bool:
    """True when the VERCEL environment variable is set to a truthy value (Vercel sets it to "1")."""
    return os.environ.get("VERCEL", "").strip().lower() in {"1", "true", "yes"}


def _default_data_dir() -> Path:
    """Default data directory. An explicit DATA_DIR always overrides this (pydantic-settings reads it)."""
    if running_on_vercel():
        return Path("/tmp/hypercard")
    return BACKEND_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    data_dir: Path = Field(default_factory=_default_data_dir)  # DATA_DIR overrides; /tmp/hypercard on Vercel
    database_url: str = ""  # empty -> sqlite file inside data_dir
    db_schema: str = ""  # optional PostgreSQL schema (search_path); used by isolated integration tests
    max_upload_mb: int = 25
    # Where original uploads live. "local" = files under DATA_DIR/uploads (Docker, local dev; the default).
    # "blob" = a private Vercel Blob store (Vercel deployments; needs BLOB_STORE_ID, set by Vercel).
    storage_backend: Literal["local", "blob"] = "local"
    # False (default) = process uploads in a background task after the 202 response (Docker, local dev).
    # True = process inside the upload request, for serverless hosts that may stop after responding.
    process_inline: bool = False
    # True (default for local/Docker) = run Alembic migrations when the app starts.
    # False (default on Vercel) = never migrate at startup; instead verify the schema is at head and refuse to start
    # if it is not. Run `python -m app.migrate` as a deploy step. See docs/DEPLOYMENT.md.
    run_migrations_on_startup: bool = True

    @model_validator(mode="after")
    def _serverless_defaults(self):
        """On Vercel, safe defaults apply unless the variable was set explicitly (an explicit value always wins)."""
        if running_on_vercel():
            if "process_inline" not in self.model_fields_set:
                self.process_inline = True
            if "run_migrations_on_startup" not in self.model_fields_set:
                self.run_migrations_on_startup = False
        return self

    @property
    def serverless(self) -> bool:
        return running_on_vercel()

    def runtime_problems(self) -> list[str]:
        """Settings that would silently lose data on a serverless host. Empty list = fine. Never includes values."""
        problems = []
        if self.serverless:
            if not self.database_url.strip() or self.effective_database_url.startswith("sqlite"):
                problems.append("DATABASE_URL must point to PostgreSQL on Vercel (SQLite on /tmp is lost between requests).")
            if self.storage_backend != "blob":
                problems.append("STORAGE_BACKEND must be 'blob' on Vercel (the function disk is temporary).")
        return problems
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # LLM provider: "none" (extractive mode) or "openai_compatible"
    llm_provider: str = "none"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 60.0

    action_timeout_s: float = 10.0
    action_max_cards: int = 25
    log_level: str = "INFO"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            url = self.database_url.strip()
            # Supabase shows "postgresql://" or "postgres://"; SQLAlchemy needs the psycopg (v3) driver name.
            for prefix in ("postgres://", "postgresql://"):
                if url.startswith(prefix):
                    return "postgresql+psycopg://" + url[len(prefix):]
            return url
        return f"sqlite:///{(self.data_dir / 'hypercard.db').as_posix()}"

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
