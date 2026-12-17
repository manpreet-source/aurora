"""Settings (env prefix AURORA_, optional .env). Use deps.get_settings() in routes."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger("aurora.config")

_DEV_SECRET = "dev-only-insecure-secret-change-me-0123456789"  # nosec B105  # noqa: S105 - dev default, rejected in prod


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AURORA_", env_file=(".env", "../.env"), extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    api_prefix: str = "/api/v1"
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"
    log_json: bool = False

    # Persistence. SQLite by default (no Postgres on the reference machine); any SQLAlchemy URL works.
    database_url: str = "sqlite:///./data/aurora.db"
    # Postgres only: isolate every AURORA table (and alembic_version) in this schema via search_path, so a shared
    # database's other tables are never touched. Empty = the server default. Ignored for SQLite.
    database_schema: str = ""
    auto_create_tables: bool = True  # Phase 1 uses create_all; alembic scaffold exists for later
    data_dir: Path = Path("./data")

    # Auth / crypto
    secret_key: str = _DEV_SECRET
    encryption_key: str | None = None  # Fernet key for provider API keys; derived from secret_key if absent
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "aurora"
    access_ttl_minutes: int = 15
    refresh_ttl_days: int = 7
    cookie_secure: bool = False  # must be True behind HTTPS (enforced in prod)
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    access_cookie: str = "aurora_access"
    refresh_cookie: str = "aurora_refresh"
    csrf_cookie: str = "aurora_csrf"
    csrf_header: str = "X-CSRF-Token"
    allow_registration: bool = True
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"])

    # Modules
    strict_modules: bool = False  # True: a module import error aborts startup instead of being skipped

    # Limits
    max_upload_mb: int = 10
    request_deadline_seconds: float = 120.0
    idempotency_ttl_hours: int = 24

    # Compute / cloud: no cloud executor ships in Phase 1; flag exists so the scheduler can say "denied".
    cloud_enabled: bool = False

    # ---- Phase 2-9 settings (all safe defaults: nothing external is contacted, nothing extra needs installing) ----
    # Task engine: "db" is the only implemented engine; "temporal" raises WorkflowEngineUnavailable (no silent fallback).
    workflow_engine: Literal["db", "temporal"] = "db"

    # Datasets / backups / sandbox / object storage locations (None = derived from data_dir or the repo `datasets/`).
    datasets_dir: Path | None = None  # default: <repo>/datasets (eval_bench / training read-only)
    backups_dir: Path | None = None  # default: <data_dir>/backups
    sandbox_dir: Path | None = None  # default: system temp, per-run subdirectories (always deleted)
    backup_retention_keep_last: int = 7
    object_storage_backend: Literal["local", "s3"] = "local"
    object_storage_dir: Path | None = None  # default: <data_dir>/objects
    s3_endpoint_url: str | None = None  # S3-compatible endpoint (MinIO etc.); implemented + stub-tested, UNVERIFIED live
    s3_bucket: str | None = None
    s3_region: str = "us-east-1"
    s3_access_key_id: SecretStr | None = None  # secret: never logged or returned by any endpoint
    s3_secret_access_key: SecretStr | None = None  # secret
    s3_path_style: bool = True

    # Egress allowlists (default deny for tools; research sources default to the four documented public APIs).
    research_egress_allowlist: list[str] = Field(default_factory=lambda: [
        "export.arxiv.org", "api.crossref.org", "api.openalex.org", "eutils.ncbi.nlm.nih.gov"])
    research_contact_email: str | None = None  # optional "polite pool" contact for Crossref/OpenAlex; unset by default
    research_cache_ttl_seconds: int = 3600
    tool_egress_allowlist: list[str] = Field(default_factory=list)  # web_fetch denies every host until set
    tool_file_root: Path | None = None  # workspace jail for the file_read tool (default: <data_dir>/workspace)

    # Embeddings / Hugging Face (providers themselves are configured via the gateway provider API).
    embedding_default_provider: str = "local_hash"  # non-neural, labelled; switch via the embeddings module
    hf_hub_url: str = "https://huggingface.co"
    hf_token: SecretStr | None = None  # optional; secret

    # Scheduler: None = on except in env=test (tests opt in explicitly). Jobs always run through the task engine.
    scheduler_enabled: bool | None = None
    scheduler_tick_seconds: float = 30.0

    # Telemetry: everything is a no-op unless enabled. Exporter endpoint is read from the standard OTEL_* env as well.
    otel_enabled: bool = False
    otel_exporter: Literal["none", "otlp", "console"] = "none"
    otel_service_name: str = "aurora-api"
    otel_exporter_otlp_endpoint: str | None = None

    # Platform hardening
    database_system_url: str | None = None  # optional privileged (BYPASSRLS) DB URL for un-tenanted work: login, refresh, workers
    rls_enabled: bool = False  # Postgres only: `SET app.tenant_id` per request; no-op on SQLite. Policies UNEXECUTED here.
    mfa_issuer: str = "Aurora"
    password_reset_ttl_minutes: int = 30
    webhook_allow_private_hosts: bool = False  # tests only: SSRF guard blocks loopback/private/link-local by default
    live_tests: bool = False  # AURORA_LIVE_TESTS=1 enables OPTIONAL live smoke tests (skipped by default)

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        """Hosting providers hand out `postgres://` / `postgresql://` URLs; the installed driver is psycopg (v3)."""
        for plain in ("postgres://", "postgresql://"):
            if v.startswith(plain):
                return "postgresql+psycopg://" + v[len(plain):]
        return v

    @model_validator(mode="after")
    def _check(self) -> Settings:
        if self.env == "prod":
            if self.secret_key == _DEV_SECRET or len(self.secret_key) < 32:
                raise ValueError("AURORA_SECRET_KEY must be set to >=32 chars in prod")
            if not self.cookie_secure:
                raise ValueError("AURORA_COOKIE_SECURE must be true in prod")
        elif self.secret_key == _DEV_SECRET:
            log.warning("Using insecure development secret key (env=%s)", self.env)
        return self

    # Resolved locations (builders must use these, never re-derive the defaults).
    @property
    def datasets_path(self) -> Path:
        return self.datasets_dir or Path(__file__).resolve().parents[2] / "datasets"

    @property
    def backups_path(self) -> Path:
        return self.backups_dir or self.data_dir / "backups"

    @property
    def object_storage_path(self) -> Path:
        return self.object_storage_dir or self.data_dir / "objects"

    @property
    def tool_file_root_path(self) -> Path:
        return self.tool_file_root or self.data_dir / "workspace"

    @property
    def scheduler_active(self) -> bool:
        return self.scheduler_enabled if self.scheduler_enabled is not None else self.env != "test"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings_cached() -> Settings:
    return Settings()
