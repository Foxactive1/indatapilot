"""SQLite authorizer enforcing read-only SQL at the database engine boundary.

The lexical validator in executor.py provides friendly error messages, but it is
not a security boundary. This authorizer is the final guard against writes,
schema changes, pragmas, transactions and attachment operations.
"""
from __future__ import annotations

from contextlib import contextmanager
import sqlite3
from collections.abc import Iterator


_DENIED_ACTIONS = {
    "SQLITE_INSERT",
    "SQLITE_UPDATE",
    "SQLITE_DELETE",
    "SQLITE_CREATE_INDEX",
    "SQLITE_CREATE_TABLE",
    "SQLITE_CREATE_TEMP_INDEX",
    "SQLITE_CREATE_TEMP_TABLE",
    "SQLITE_CREATE_TEMP_TRIGGER",
    "SQLITE_CREATE_TEMP_VIEW",
    "SQLITE_CREATE_TRIGGER",
    "SQLITE_CREATE_VIEW",
    "SQLITE_DROP_INDEX",
    "SQLITE_DROP_TABLE",
    "SQLITE_DROP_TEMP_INDEX",
    "SQLITE_DROP_TEMP_TABLE",
    "SQLITE_DROP_TEMP_TRIGGER",
    "SQLITE_DROP_TEMP_VIEW",
    "SQLITE_DROP_TRIGGER",
    "SQLITE_DROP_VIEW",
    "SQLITE_ALTER_TABLE",
    "SQLITE_REINDEX",
    "SQLITE_ANALYZE",
    "SQLITE_ATTACH",
    "SQLITE_DETACH",
    "SQLITE_PRAGMA",
    "SQLITE_TRANSACTION",
    "SQLITE_SAVEPOINT",
}
_DENIED_CODES = {
    getattr(sqlite3, name)
    for name in _DENIED_ACTIONS
    if hasattr(sqlite3, name)
}
_DENIED_FUNCTIONS = {"load_extension", "readfile", "writefile"}


def _authorize(action: int, arg1: str | None, arg2: str | None,
               database: str | None, trigger: str | None) -> int:
    """Return SQLITE_DENY for operations outside the read-only contract."""
    if action in _DENIED_CODES:
        return sqlite3.SQLITE_DENY
    if action == getattr(sqlite3, "SQLITE_FUNCTION", -1):
        function_name = (arg2 or arg1 or "").lower()
        if function_name in _DENIED_FUNCTIONS:
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


@contextmanager
def readonly_connection(db: sqlite3.Connection) -> Iterator[None]:
    """Temporarily enforce read-only SQL on a shared SQLite connection."""
    db.set_authorizer(_authorize)
    try:
        yield
    finally:
        # Do not leave a connection-wide policy behind for import/maintenance
        # operations that legitimately need to write.
        db.set_authorizer(None)
