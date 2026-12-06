"""Database engine, session factory, schema initialization, and per-account lock manager."""

import os
import threading
from contextlib import contextmanager
from typing import Dict, Generator
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.src.core.config import get_settings
from backend.src.database.orm import Base


class AccountLockManager:
    """Thread-safe registry of per-client reentrant locks preventing concurrent portfolio corruption."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: Dict[str, threading.RLock] = {}

    def get_lock(self, client_id: str) -> threading.RLock:
        with self._guard:
            if client_id not in self._locks:
                self._locks[client_id] = threading.RLock()
            return self._locks[client_id]

    @contextmanager
    def acquire(self, client_id: str) -> Generator[None, None, None]:
        lock = self.get_lock(client_id)
        lock.acquire()
        try:
            yield
        finally:
            lock.release()


_ACCOUNT_LOCK_MANAGER = AccountLockManager()
_SQLITE_WRITE_LOCK = threading.RLock()


def get_account_lock_manager() -> AccountLockManager:
    return _ACCOUNT_LOCK_MANAGER


@contextmanager
def sqlite_write_guard(db: Session) -> Generator[None, None, None]:
    """Serialize SQLite write transactions only; no-op for multi-writer engines like PostgreSQL."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        with _SQLITE_WRITE_LOCK:
            yield
    else:
        yield


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    connect_args = {}
    if url.startswith("sqlite"):
        db_path = url.replace("sqlite:///", "", 1)
        if db_path != ":memory:":
            parent = os.path.dirname(db_path)
            if parent:
                os.makedirs(parent, exist_ok=True)
        connect_args = {"check_same_thread": False, "timeout": 30}

    engine = create_engine(
        url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.close()

    return engine


_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None
_engine_lock = threading.Lock()


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = build_engine()
    return _engine


def get_session_factory() -> sessionmaker:
    global _engine, _SessionLocal
    if _SessionLocal is None:
        with _engine_lock:
            if _engine is None:
                _engine = build_engine()
            if _SessionLocal is None:
                _SessionLocal = sessionmaker(
                    bind=_engine,
                    autocommit=False,
                    autoflush=False,
                    expire_on_commit=False,
                )
    return _SessionLocal


def init_db(engine: Engine | None = None) -> None:
    target_engine = engine or get_engine()
    Base.metadata.create_all(bind=target_engine)


def reset_engine(database_url: str | None = None) -> Engine:
    """Reset global engine/session factory (used by tests or custom DB URLs)."""
    global _engine, _SessionLocal
    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
        _engine = build_engine(database_url)
        _SessionLocal = sessionmaker(
            bind=_engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
        )
        init_db(_engine)
        return _engine


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
