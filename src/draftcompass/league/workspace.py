"""Open and migrate the local league and draft workspace."""

from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
import sqlite3

from draftcompass.data.inputs import DataError, MissingInput, data_directory


MIGRATIONS = ("workspace.sql", "recommendation_shown.sql")


def default_workspace():
    return data_directory() / "workspace.sqlite"


@contextmanager
def workspace(path, *, writable=False, create=False):
    path = Path(path).resolve()
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise MissingInput(f"Missing DraftCompass workspace: {path}")
    mode = "rwc" if create else "rw" if writable else "ro"
    conn = sqlite3.connect(path.as_uri() + f"?mode={mode}", uri=True, timeout=15, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not 0 <= version <= len(MIGRATIONS):
            raise DataError(f"Unsupported workspace schema version {version}: {path}")
        if version == 0:
            if not create:
                raise DataError(f"Workspace schema {version} requires migration through a league import")
            conn.execute("BEGIN IMMEDIATE")
            migrate(conn, target=1)
            conn.commit()
        yield conn
    finally:
        conn.close()


def migrate(conn, *, target):
    """Apply migrations inside the caller's write transaction."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if not conn.in_transaction or not 0 <= version <= len(MIGRATIONS) or not 1 <= target <= len(MIGRATIONS):
        raise DataError("Invalid workspace migration")
    if version == 0 and conn.execute("SELECT 1 FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'").fetchone():
        raise DataError("The version-zero file already has tables and is not an empty DraftCompass workspace")
    for new_version, name in enumerate(MIGRATIONS[version:target], version + 1):
        sql = files("draftcompass.league").joinpath("schema", name).read_text(encoding="utf-8")
        # executescript commits an existing transaction. Run each complete statement in this one.
        pending = ""
        for line in sql.splitlines(keepends=True):
            pending += line
            if sqlite3.complete_statement(pending):
                conn.execute(pending)
                pending = ""
        if pending.strip():
            raise DataError(f"Incomplete workspace migration: {name}")
        conn.execute(f"PRAGMA user_version = {new_version}")
