"""SQLCipher connection lifecycle and encrypted snapshot operations."""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager, suppress
from pathlib import Path
from sqlite3 import Connection
from typing import Iterator

from zata_ops.vault.unlock import KEY_SIZE, VaultError

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE vault_meta (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    uuid TEXT NOT NULL,
    schema_version INTEGER NOT NULL
);
CREATE TABLE config_changes (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    change_id TEXT NOT NULL UNIQUE,
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    source TEXT NOT NULL,
    action TEXT NOT NULL
);
CREATE TABLE config_entries (
    entry_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('server', 'service', 'deploy_target', 'credential')),
    name TEXT NOT NULL,
    current_revision_id TEXT NOT NULL,
    UNIQUE (kind, name),
    FOREIGN KEY (entry_id, current_revision_id)
        REFERENCES config_revisions (entry_id, revision_id) DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE config_revisions (
    revision_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL REFERENCES config_entries (entry_id),
    version INTEGER NOT NULL,
    change_id TEXT NOT NULL REFERENCES config_changes (change_id),
    payload TEXT NOT NULL,
    deleted INTEGER NOT NULL CHECK (deleted IN (0, 1)),
    UNIQUE (entry_id, revision_id),
    UNIQUE (entry_id, version)
);
CREATE TABLE credential_access_events (
    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
    operation_id TEXT NOT NULL,
    revision_id TEXT NOT NULL REFERENCES config_revisions (revision_id),
    occurred_at TEXT NOT NULL,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL,
    actor_uid TEXT NOT NULL
);
"""


def _key_expression(database_key: bytes) -> str:
    if len(database_key) != KEY_SIZE:
        raise VaultError("vault_invalid_database_key")
    return f"x'{database_key.hex()}'"


@contextmanager
def open_database(
    database_path: Path, database_key: bytes, *, create: bool = False
) -> Iterator[Connection]:
    """Open SQLCipher with a raw key and verify the encrypted schema is readable."""
    if sys.platform not in {"darwin", "linux"}:
        raise VaultError("vault_platform_unsupported")
    try:
        from sqlcipher3 import dbapi2
    except ImportError:
        raise VaultError("vault_sqlcipher_unavailable") from None

    key_expression = _key_expression(database_key)
    if create:
        os.close(os.open(database_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    if database_path.is_symlink() or not database_path.is_file():
        raise VaultError("vault_database_unavailable")
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = database_path.with_name(database_path.name + suffix)
        if sidecar.is_symlink() or (sidecar.exists() and not sidecar.is_file()):
            raise VaultError("vault_database_sidecar_invalid")

    database = None
    try:
        database = dbapi2.connect(
            f"{database_path.absolute().as_uri()}?mode=rw", uri=True
        )
        database.execute(f'PRAGMA key = "{key_expression}"')
        cipher_version = database.execute("PRAGMA cipher_version").fetchone()
        if not cipher_version or not cipher_version[0]:
            raise VaultError("vault_sqlcipher_unavailable")
        database.execute("SELECT count(*) FROM sqlite_master").fetchone()
        database.execute("PRAGMA temp_store = MEMORY")
        database.execute("PRAGMA journal_mode = DELETE")
        database.execute("PRAGMA synchronous = FULL")
        database.execute("PRAGMA foreign_keys = ON")
        yield database
    except dbapi2.Error:
        raise VaultError("vault_database_operation_failed") from None
    finally:
        if database is not None:
            database.close()


def initialize_database(database: Connection, vault_id: str) -> None:
    """Create the schema and record the vault identifier in one transaction."""
    database.executescript("BEGIN;\n" + SCHEMA)
    database.execute(
        "INSERT INTO vault_meta VALUES (1, ?, ?)", (vault_id, SCHEMA_VERSION)
    )
    database.commit()


def verify_database(database: Connection, expected_id: str) -> None:
    """Reject unexpected vault identity or schema version."""
    actual_metadata = database.execute(
        "SELECT uuid, schema_version FROM vault_meta WHERE singleton = 1"
    ).fetchone()
    if actual_metadata != (expected_id, SCHEMA_VERSION):
        raise VaultError("vault_identity_or_schema_mismatch")


def export_snapshot(
    database: Connection, snapshot_path: Path, database_key: bytes
) -> None:
    """Export committed database state directly into a fresh encrypted snapshot."""
    key_expression = _key_expression(database_key)
    os.close(os.open(snapshot_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
    try:
        database.execute(
            "ATTACH DATABASE ? AS vault_snapshot KEY ?",
            (str(snapshot_path), key_expression),
        )
        try:
            database.execute("SELECT sqlcipher_export('vault_snapshot')").fetchone()
        finally:
            database.execute("DETACH DATABASE vault_snapshot")
    except BaseException:
        with suppress(OSError):
            snapshot_path.unlink()
        raise
