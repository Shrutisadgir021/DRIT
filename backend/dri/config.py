import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env(name: str, default=None):
    v = os.environ.get(name)
    return v if v not in (None, "") else default


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DRI_DATA_DIR", BACKEND_DIR / "data")))
    database_url: str | None = field(default_factory=lambda: _env("DRI_DATABASE_URL"))
    # Redis URL enables Celery background jobs (async validation, continuous validation scheduler)
    redis_url: str | None = field(default_factory=lambda: _env("DRI_REDIS_URL"))
    token_ttl_hours: int = field(default_factory=lambda: int(_env("DRI_TOKEN_TTL_HOURS", "12")))
    frontend_dist: Path = field(
        default_factory=lambda: Path(_env("DRI_FRONTEND_DIST", BACKEND_DIR.parent / "frontend" / "dist"))
    )
    seed_demo: bool = field(default_factory=lambda: _env("DRI_SEED_DEMO", "1") == "1")
    drift_scan_seconds: int = field(default_factory=lambda: int(_env("DRI_DRIFT_SCAN_SECONDS", "60")))
    full_validation_minutes: int = field(default_factory=lambda: int(_env("DRI_FULL_VALIDATION_MINUTES", "15")))
    # browser-facing links shown in the dashboard (only set when those services run, e.g. the Docker stack)
    grafana_url: str | None = field(default_factory=lambda: _env("DRI_GRAFANA_URL"))
    prometheus_url: str | None = field(default_factory=lambda: _env("DRI_PROMETHEUS_URL"))
    # backup restore tests: auto (PostgreSQL scratch databases if available, else SQLite) | postgres (required) | sqlite
    restore_engine: str = field(default_factory=lambda: _env("DRI_RESTORE_ENGINE", "auto"))
    # optional admin URL of a PostgreSQL server for scratch restore databases (default: the main database server)
    restore_pg_url: str | None = field(default_factory=lambda: _env("DRI_RESTORE_PG_URL"))

    def restore_engine_obj(self):
        from .engine.restore_engines import select_engine
        return select_engine(self.restore_engine, self.database_url, self.restore_pg_url)

    def __post_init__(self):
        self.data_dir = Path(self.data_dir)
        if not self.database_url:
            self.database_url = f"sqlite:///{(self.data_dir / 'dri.sqlite3').as_posix()}"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def sandbox_dir(self) -> Path:
        return self.data_dir / "sandbox"

    def ensure_dirs(self):
        for d in (self.data_dir, self.backups_dir, self.sandbox_dir):
            d.mkdir(parents=True, exist_ok=True)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def set_settings(s: Settings):
    global _settings
    _settings = s
