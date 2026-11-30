# ----------------------------------------------------------------------
# app/core/database.py
# Owner: Shared (Member 1 owns; ask before changing)
# Purpose: Database engine, session factory, Base, get_db dependency.
# ----------------------------------------------------------------------
"""Database engine, session factory and the declarative Base used by every model."""

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.core.config import settings

_is_sqlite = settings.DATABASE_URL.startswith("sqlite")
_connect_args = {"check_same_thread": False} if _is_sqlite else {}

if settings.DATABASE_URL in {"sqlite://", "sqlite:///:memory:"}:
    _engine_options = {"poolclass": StaticPool}
    _pool_pre_ping = False
elif _is_sqlite:
    _engine_options = {}
    _pool_pre_ping = False
elif ":6543/" in settings.DATABASE_URL:
    # Supabase transaction pooler (port 6543) handles pooling externally;
    # skip pool_pre_ping to avoid an extra SELECT 1 roundtrip on every checkout.
    _engine_options = {"poolclass": NullPool}
    _pool_pre_ping = False
else:
    _engine_options = {"pool_size": 5, "max_overflow": 10, "pool_recycle": 300}
    _pool_pre_ping = True

engine = create_engine(
    settings.DATABASE_URL,
    pool_pre_ping=_pool_pre_ping,
    connect_args=_connect_args,
    **_engine_options,
)

# The SQLite imports live in their own PostgreSQL schemas to preserve the
# independent ID spaces of subflow.db and test_flow.db. Let the app select one
# schema while leaving SQLite and the default PostgreSQL public schema alone.
if engine.dialect.name == "postgresql":
    engine = engine.execution_options(
        schema_translate_map={None: settings.DB_SCHEMA}
    )

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    """Parent class of all SQLAlchemy models."""


def get_db():
    """FastAPI dependency: one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
