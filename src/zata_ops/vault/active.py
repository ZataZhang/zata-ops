"""Locate and open the active encrypted local configuration store."""

from __future__ import annotations

import json
import os
import stat
import sys
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from sqlite3 import Connection
from typing import Iterator

from zata_ops.vault.store import SCHEMA_VERSION, open_database, verify_database
from zata_ops.vault.unlock import VaultError, unwrap_key

DATABASE_NAME = "vault.db"
KEY_PACKAGE_NAME = "vault.key.age"
MARKER_NAME = "store.json"
LOCK_NAME = ".vault.lock"
SWITCH_NAME = ".vault-switch.json"
VAULT_FILES = (DATABASE_NAME, KEY_PACKAGE_NAME, MARKER_NAME)
_HELD_LOCKS: ContextVar[frozenset[Path]] = ContextVar(
    "vault_operation_locks", default=frozenset()
)


def has_vault(directory: Path) -> bool:
    """Detect partial vault state too, so callers never fall back on corruption."""
    return any(
        os.path.lexists(directory / name) for name in (*VAULT_FILES, SWITCH_NAME)
    )


def activation_marker(directory: Path) -> bytes | None:
    """Read the current marker under the caller's operation lock."""
    if not has_vault(directory):
        return None
    marker_path = directory / MARKER_NAME
    if marker_path.is_symlink() or not marker_path.is_file():
        raise VaultError("vault_marker_invalid")
    return marker_path.read_bytes()


@contextmanager
def operation_lock(directory: Path) -> Iterator[None]:
    """Serialize operations on the directory using its stable lock file."""
    if sys.platform not in {"darwin", "linux"}:
        raise VaultError("vault_platform_unsupported")
    import fcntl

    if any(
        path.is_symlink()
        for path in (directory.absolute(), *directory.absolute().parents)
    ):
        raise VaultError("vault_directory_symlink")
    lock_key = directory.resolve()
    held_locks = _HELD_LOCKS.get()
    if lock_key in held_locks:
        yield
        return
    descriptor = os.open(
        directory / LOCK_NAME,
        os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
        0o600,
    )
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise VaultError("vault_lock_invalid")
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        lock_token = _HELD_LOCKS.set(held_locks | {lock_key})
        try:
            yield
        finally:
            _HELD_LOCKS.reset(lock_token)
    finally:
        os.close(descriptor)


@contextmanager
def private_operation(directory: Path) -> Iterator[None]:
    """Coordinate existing folder operations on vault-capable platforms."""
    if sys.platform not in {"darwin", "linux"} or not directory.is_dir():
        yield
        return
    with operation_lock(directory):
        from zata_ops.vault.activation import recover_initialization

        recover_initialization(directory)
        yield


@contextmanager
def open_active_vault(directory: Path) -> Iterator[Connection]:
    """Hold the operation lock until the verified database connection closes."""
    if not has_vault(directory):
        raise VaultError("vault_not_initialized")
    with operation_lock(directory):
        from zata_ops.vault.activation import recover_initialization

        recover_initialization(directory)
        with open_verified_vault(directory) as database:
            yield database


@contextmanager
def open_verified_vault(directory: Path) -> Iterator[Connection]:
    """Verify the vault files while the caller holds the operation lock."""
    for name in VAULT_FILES:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise VaultError("vault_files_missing_or_invalid")
    try:
        marker = json.loads((directory / MARKER_NAME).read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError):
        raise VaultError("vault_marker_invalid") from None
    if (
        not isinstance(marker, dict)
        or marker.get("store") != "vault"
        or marker.get("schema_version") != SCHEMA_VERSION
        or not isinstance(marker.get("uuid"), str)
        or not marker["uuid"]
    ):
        raise VaultError("vault_marker_invalid")
    database_key = unwrap_key(directory / KEY_PACKAGE_NAME)
    with open_database(directory / DATABASE_NAME, database_key) as database:
        verify_database(database, marker["uuid"])
        yield database
