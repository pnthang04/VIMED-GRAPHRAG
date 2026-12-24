import time
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

import psycopg
from pgvector.psycopg import register_vector
from psycopg.pq import TransactionStatus
from psycopg.rows import dict_row

from app.config import DATABASE_URL

SCHEMA = Path(__file__).with_name("schema.sql")
MAX_IDLE = 5
IDLE_SECONDS = 60  # older idle connections are replaced: Neon drops them when it suspends

_initialized = False
_lock = Lock()
_idle = []  # (connection, time it was returned); list append and pop are thread-safe


def _open():
    # Neon's pooled address is a PgBouncer in transaction mode, which does not keep prepared statements.
    connection = psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True,
                                 prepare_threshold=None, connect_timeout=15)
    try:
        ensure_schema(connection)
        register_vector(connection)
        return connection
    except Exception:
        connection.close()
        raise


def _reuse():
    """Return an idle connection that still answers, or None."""
    while True:
        try:
            connection, returned = _idle.pop()
        except IndexError:
            return None
        if time.monotonic() - returned < IDLE_SECONDS:
            try:
                connection.execute("SELECT 1")
                return connection
            except psycopg.Error:
                pass
        connection.close()


@contextmanager
def _borrow():
    connection = _reuse() or _open()
    try:
        yield connection
    finally:
        if connection.info.transaction_status == TransactionStatus.IDLE and len(_idle) < MAX_IDLE:
            _idle.append((connection, time.monotonic()))
        else:
            connection.close()


@contextmanager
def connect():
    """One transaction: commit on success, roll back on error."""
    with _borrow() as connection, connection.transaction():
        yield connection


def ensure_schema(connection) -> None:
    global _initialized
    if _initialized:
        return
    with _lock:
        if _initialized:
            return
        with connection.transaction():
            connection.execute(SCHEMA.read_text(encoding="utf-8"))
        _initialized = True


def fetch_one(query: str, params=()):
    with _borrow() as connection:
        return connection.execute(query, params).fetchone()


def fetch_all(query: str, params=()):
    with _borrow() as connection:
        return connection.execute(query, params).fetchall()


def execute(query: str, params=()):
    with _borrow() as connection:
        return connection.execute(query, params).rowcount
