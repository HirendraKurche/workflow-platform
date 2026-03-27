"""
Database
--------
SQLAlchemy engine + session factory.
Supports SQLite (zero config, default) and PostgreSQL (set DATABASE_URL).
"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from app.config import settings


# ── Base class all ORM models inherit from ────────────────────────────────────

class Base(DeclarativeBase):
    pass


# ── Engine ────────────────────────────────────────────────────────────────────

connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}  # required for SQLite with FastAPI

engine = create_engine(settings.DATABASE_URL, connect_args=connect_args)

# ── Session factory ───────────────────────────────────────────────────────────

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# ── Helper: create all tables on startup ──────────────────────────────────────

def init_db():
    """Create all tables defined in ORM models. Safe to call multiple times."""
    from app.models import db_models  # noqa: F401 — ensure models are registered
    Base.metadata.create_all(bind=engine)


# ── FastAPI dependency ────────────────────────────────────────────────────────

def get_db():
    """Yield a DB session and close it after the request completes."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
