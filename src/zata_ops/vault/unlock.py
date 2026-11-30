"""Read and write age-encrypted database keys."""

from __future__ import annotations

import hashlib
import os
import secrets
import subprocess
from pathlib import Path

from zata_ops.private_config_backup import backup_identity_path, backup_recipient_path

KEY_SIZE = 32


class VaultError(ValueError):
    """A vault error whose message is safe to display."""


def recipient_digest() -> str:
    """Return a stable digest of the configured recipient file."""
    return hashlib.sha256(backup_recipient_path().read_bytes()).hexdigest()


def create_key_package(package_path: Path) -> bytes:
    """Generate a random key, persist its age ciphertext, and return the key."""
    database_key = secrets.token_bytes(KEY_SIZE)
    encryption = subprocess.run(
        ["age", "--encrypt", "-R", str(backup_recipient_path())],
        input=database_key,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if encryption.returncode or not encryption.stdout:
        raise VaultError("vault_key_encryption_failed")
    file_descriptor = os.open(package_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(file_descriptor, "wb") as key_package:
        key_package.write(encryption.stdout)
        key_package.flush()
        os.fsync(key_package.fileno())
    return database_key


def unwrap_key(package_path: Path) -> bytes:
    """Use the configured identity to read a database key into memory."""
    if package_path.is_symlink() or not package_path.is_file():
        raise VaultError("vault_key_package_unavailable")
    with subprocess.Popen(
        ["age", "--decrypt", "-i", str(backup_identity_path()), str(package_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as decryption:
        assert decryption.stdout is not None
        try:
            database_key = decryption.stdout.read(KEY_SIZE + 1)
            if len(database_key) != KEY_SIZE or decryption.wait():
                raise VaultError("vault_identity_unlock_failed")
        finally:
            if decryption.poll() is None:
                decryption.kill()
                decryption.wait()
    return database_key
