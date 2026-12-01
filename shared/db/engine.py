from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.config import get_settings

_engine = None
_session_factory = None


def _normalize_db_url(url: str) -> str:
    u = url.strip()
    if u.startswith("postgres://"):
        return "postgresql+asyncpg://" + u[len("postgres://"):]
    if u.startswith("postgresql://"):
        return "postgresql+asyncpg://" + u[len("postgresql://"):]
    return u


def _is_sqlite(url: str) -> bool:
    return url.strip().lower().startswith("sqlite")


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = _normalize_db_url(settings.database_url)
        kwargs: dict[str, object] = {"echo": False}
        if _is_sqlite(db_url):
            kwargs["connect_args"] = {"check_same_thread": False}
        else:
            kwargs["pool_pre_ping"] = True
        _engine = create_async_engine(db_url, **kwargs)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_db() -> AsyncSession:
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            yield session


async def init_db() -> None:
    """Enable WAL mode for SQLite; no-op for PostgreSQL."""
    settings = get_settings()
    if not _is_sqlite(settings.database_url):
        return
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("PRAGMA journal_mode=WAL"))


_SQLITE_COLUMN_MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "patients": [
        ("age", "INTEGER"),
        ("gender", "VARCHAR(32)"),
        ("language", "VARCHAR(10) DEFAULT 'en'"),
        ("channel", "VARCHAR(20) DEFAULT 'voice'"),
        ("consent_given", "BOOLEAN DEFAULT 1"),
        ("opted_out", "BOOLEAN DEFAULT 0"),
        ("condition_id", "VARCHAR(36)"),
        ("preferred_call_time", "VARCHAR(10) DEFAULT '09:00'"),
        ("schedule_paused", "BOOLEAN DEFAULT 0"),
        ("risk_score", "INTEGER DEFAULT 0"),
    ],
    "patient_interactions": [
        ("scheduled_at", "DATETIME"),
        ("completed_at", "DATETIME"),
        ("status", "VARCHAR(32) DEFAULT 'completed'"),
        ("audio_uri", "VARCHAR(512)"),
        ("attempt_number", "INTEGER DEFAULT 1"),
    ],
    "alerts": [
        ("risk_score", "INTEGER DEFAULT 50"),
        ("status", "VARCHAR(32) DEFAULT 'open'"),
        ("triggered_rules_json", "TEXT"),
        ("assigned_to", "VARCHAR(36)"),
        ("resolution_note", "TEXT"),
        ("resolved_at", "DATETIME"),
    ],
    "audit_logs": [
        ("actor_email", "VARCHAR(255)"),
        ("actor_role", "VARCHAR(32)"),
    ],
}


async def create_all_tables() -> None:
    from shared.db.models import Base

    settings = get_settings()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if not _is_sqlite(settings.database_url):
            return
        for table_name, columns in _SQLITE_COLUMN_MIGRATIONS.items():
            res = await conn.execute(text(f"PRAGMA table_info({table_name})"))
            existing = {row[1] for row in res.fetchall()}
            for col_name, col_def in columns:
                if col_name not in existing:
                    await conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    )
