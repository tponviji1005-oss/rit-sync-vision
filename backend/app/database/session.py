"""
RIT Sync Vision - Database Session and Engine Configuration
"""

import os
from pathlib import Path
from typing import Generator
from backend.app.core.config import settings

try:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker, Session
    from sqlalchemy.pool import StaticPool

    connect_args = {}
    engine_kwargs = {}
    if settings.DATABASE_URL.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        db_path = settings.DATABASE_URL.replace("sqlite:///", "")
        if not db_path or db_path == ":memory:":
            # Every new in-memory SQLite connection is a separate empty database;
            # share a single connection so tables and data are visible everywhere.
            engine_kwargs["poolclass"] = StaticPool
        elif not db_path.startswith(":"):
            db_file = Path(db_path)
            db_file.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        **engine_kwargs,
    )

    SessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    _tables_ready = False

    def import_all_models() -> None:
        """Import every model module so Base.metadata knows all tables (also used by Alembic)."""
        import backend.app.modules.users.models  # noqa: F401
        import backend.app.modules.students.models  # noqa: F401
        import backend.app.modules.classrooms.models  # noqa: F401
        import backend.app.modules.subjects.models  # noqa: F401
        import backend.app.modules.sessions.models  # noqa: F401
        import backend.app.modules.attendance.models  # noqa: F401
        import backend.app.modules.synchronization.models  # noqa: F401
        import backend.app.modules.audit_logs.models  # noqa: F401
        import backend.app.modules.face_registration.models  # noqa: F401
        import backend.app.modules.edge_sync.models  # noqa: F401

    def init_db() -> None:
        """
        Development and tests: create missing tables on first use.
        Production (APP_ENV=production): the schema is owned by Alembic; refuse to run on a
        database that has not been migrated (`alembic upgrade head`).
        """
        global _tables_ready
        if _tables_ready:
            return
        from backend.app.database.base import Base

        import_all_models()
        if settings.APP_ENV.lower() == "production":
            from sqlalchemy import inspect

            if "alembic_version" not in inspect(engine).get_table_names():
                raise RuntimeError("Database is not migrated: run `alembic upgrade head` before starting")
        else:
            Base.metadata.create_all(bind=engine)
        _tables_ready = True

    def get_db() -> Generator[Session, None, None]:
        """
        FastAPI dependency that yields a SQLAlchemy database session.
        Ensures the session is cleanly closed after request completion.
        """
        init_db()
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

except ImportError:
    import sqlite3

    class _MockCursor:
        def __init__(self, cursor):
            self._cursor = cursor

        def fetchone(self):
            return self._cursor.fetchone()

        def fetchall(self):
            return self._cursor.fetchall()

    class _MockSession:
        def __init__(self, connection, is_shared: bool = False):
            self.connection = connection
            self.is_shared = is_shared

        def close(self):
            if self.connection and not self.is_shared:
                self.connection.close()

        def commit(self):
            if self.connection:
                self.connection.commit()

        def rollback(self):
            if self.connection:
                self.connection.rollback()

        def execute(self, statement, *args, **kwargs):
            if self.connection:
                sql = str(statement)
                cursor = self.connection.cursor()
                cursor.execute(sql, *args, **kwargs)
                return _MockCursor(cursor)

    engine = None
    SessionLocal = None
    _shared_mem_conn = None

    def get_db():
        """
        Fallback SQLite session dependency when SQLAlchemy is not installed.
        Supports shared in-memory databases for tests.
        """
        global _shared_mem_conn
        db_path = settings.DATABASE_URL.replace("sqlite:///", "")
        if not db_path or db_path == ":memory:":
            if _shared_mem_conn is None:
                _shared_mem_conn = sqlite3.connect("file::memory:?cache=shared", uri=True, check_same_thread=False)
            session = _MockSession(_shared_mem_conn, is_shared=True)
            try:
                yield session
            finally:
                pass
        else:
            if not db_path.startswith(":"):
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(db_path, check_same_thread=False)
            session = _MockSession(conn, is_shared=False)
            try:
                yield session
            finally:
                session.close()
