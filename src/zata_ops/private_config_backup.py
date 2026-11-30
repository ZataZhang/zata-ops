"""Create restricted local snapshots of private configuration files."""

from __future__ import annotations

import hashlib
import io
import os
import subprocess
import tempfile
from contextlib import contextmanager
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from sqlite3 import Connection
from typing import Iterator

BACKUP_PATTERN = "private-*.tar.gz.age"
MAX_ENCRYPTED_PAYLOAD_BYTES = 512 * 1024 * 1024
KEEP_BACKUPS = 20


def backup_identity_path() -> Path:
    """Resolve the configured age decryption identity."""
    return Path(
        os.environ.get("ZATA_BACKUP_IDENTITY", "~/.ssh/id_ed25519")
    ).expanduser()


def backup_recipient_path() -> Path:
    """Resolve the configured age recipients file."""
    persistent_recipients_path = Path.home() / ".ssh/zata-backup-recipients.txt"
    default_recipient_path = (
        persistent_recipients_path
        if persistent_recipients_path.exists()
        else Path.home() / ".ssh/id_ed25519.pub"
    )
    return Path(
        os.environ.get("ZATA_BACKUP_RECIPIENT", str(default_recipient_path))
    ).expanduser()


@contextmanager
def open_backup_archive(archive_path: Path) -> Iterator[tarfile.TarFile]:
    """Open an encrypted backup or a legacy gzip archive.

    Args:
        archive_path: Archive to authenticate, decrypt, and inspect.

    Yields:
        Readable tar archive with the existing restore validation applied later.

    Raises:
        OSError: The archive or age executable cannot be accessed.
        ValueError: Decryption fails or the compressed payload exceeds the limit.
        tarfile.TarError: The decrypted payload is not a gzip tar archive.
    """
    if archive_path.suffix != ".age":
        with tarfile.open(archive_path, mode="r:gz") as archive:
            yield archive
        return
    identity_path = backup_identity_path()
    with subprocess.Popen(
        ["age", "--decrypt", "-i", str(identity_path), str(archive_path.resolve())],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as decrypt_process:
        assert decrypt_process.stdout is not None
        try:
            compressed_payload = decrypt_process.stdout.read(
                MAX_ENCRYPTED_PAYLOAD_BYTES + 1
            )
            if len(compressed_payload) > MAX_ENCRYPTED_PAYLOAD_BYTES:
                raise ValueError("decrypted compressed archive exceeds size limit")
            if decrypt_process.wait() != 0:
                raise ValueError(
                    "age decryption failed; check backup identity and archive"
                )
        finally:
            if decrypt_process.poll() is None:
                decrypt_process.kill()
                decrypt_process.wait()
    with tarfile.open(fileobj=io.BytesIO(compressed_payload), mode="r:gz") as archive:
        yield archive


def _list_configuration_files(private_dir: Path) -> list[Path]:
    if private_dir.is_symlink() or not private_dir.is_dir():
        raise ValueError("private configuration directory is missing or is a symlink")
    backup_dir = private_dir / "backups"
    if backup_dir.is_symlink():
        raise ValueError("backup directory must not be a symlink")
    reminder_path = private_dir / ".copy-reminder"
    if reminder_path.is_symlink():
        raise ValueError("reminder state must not be a symlink")
    if reminder_path.exists() and not reminder_path.is_file():
        raise ValueError("reminder state must be a regular file")

    configuration_paths = []
    for configuration_path in private_dir.rglob("*"):
        relative_path = configuration_path.relative_to(private_dir)
        if (
            relative_path.parts[0] == "backups"
            or relative_path.name == ".copy-reminder"
            or relative_path.parts[0] == ".vault.lock"
        ):
            continue
        if configuration_path.is_symlink():
            raise ValueError("configuration symlinks are unsupported")
        if configuration_path.is_file():
            configuration_paths.append(configuration_path)
        elif not configuration_path.is_dir():
            raise ValueError("special configuration files are unsupported")
    return configuration_paths


def _create_archive(
    private_dir: Path,
    *,
    protected_backup_paths: tuple[Path, ...] = (),
    substitutions: dict[str, Path] | None = None,
) -> Path:
    """Encrypt private configuration to an SSH public key without following symlinks.

    Args:
        private_dir: Directory containing local private configuration. Encryption uses
            ZATA_BACKUP_RECIPIENT, the persistent backup recipients file when
            present, or the default SSH Ed25519 public key file.
        protected_backup_paths: Archives that retention must not remove.

    Returns:
        Path to the completed archive.

    Raises:
        OSError: A file cannot be read or the archive cannot be written.
        ValueError: The directory is missing, symbolic, or contains unsupported files.
    """
    if backup_identity_path().resolve().is_relative_to(private_dir.resolve()):
        raise ValueError(
            "backup identity must be stored outside the private configuration directory"
        )
    archive_sources = {
        path.relative_to(private_dir).as_posix(): path
        for path in _list_configuration_files(private_dir)
        if not path.name.startswith((".vault-journal-", ".vault-marker-"))
        and path.relative_to(private_dir).parts[0]
        not in {
            ".vault.lock",
            ".vault-switch.json",
            "vault.db-journal",
            "vault.db-wal",
            "vault.db-shm",
        }
    }
    archive_sources.update(substitutions or {})
    configuration_paths = archive_sources
    if not configuration_paths:
        raise ValueError("no private configuration files found")
    backup_dir = private_dir / "backups"
    backup_dir.mkdir(mode=0o700, exist_ok=True)
    backup_dir.chmod(0o700)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive_path = backup_dir / f"private-{timestamp}.tar.gz.age"
    partial_path = archive_path.with_suffix(".partial")
    try:
        recipient_path = backup_recipient_path()
        with io.BytesIO() as archive_buffer:
            with tarfile.open(fileobj=archive_buffer, mode="w:gz") as archive:
                for archive_name, configuration_path in sorted(
                    configuration_paths.items()
                ):
                    archive.add(
                        configuration_path,
                        arcname=archive_name,
                        recursive=False,
                    )
            with partial_path.open("xb") as encrypted_file:
                os.chmod(partial_path, 0o600)
                encryption_result = subprocess.run(
                    ["age", "--encrypt", "-R", str(recipient_path)],
                    input=archive_buffer.getvalue(),
                    stdout=encrypted_file,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
                if encryption_result.returncode != 0:
                    raise ValueError(
                        "age encryption failed; no plaintext backup was saved"
                    )
                encrypted_file.flush()
                os.fsync(encrypted_file.fileno())
        partial_path.replace(archive_path)
        if hasattr(os, "O_DIRECTORY"):
            directory_descriptor = os.open(backup_dir, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_descriptor)
            finally:
                os.close(directory_descriptor)
    finally:
        partial_path.unlink(missing_ok=True)
    protected_backup_path_strings = {
        str(protected_backup_path.resolve())
        for protected_backup_path in protected_backup_paths
    }
    retained_backup_paths = [
        candidate_backup_path
        for candidate_backup_path in sorted(
            backup_dir.glob(BACKUP_PATTERN), reverse=True
        )
        if str(candidate_backup_path.resolve()) not in protected_backup_path_strings
    ]
    expired_backups = retained_backup_paths[KEEP_BACKUPS:]
    for expired_backup in expired_backups:
        expired_backup.unlink()
    return archive_path


def create_backup(
    private_dir: Path, *, protected_backup_paths: tuple[Path, ...] = ()
) -> Path:
    """Archive file-mode data or export a consistent encrypted vault snapshot."""
    from zata_ops.vault.active import has_vault, open_active_vault, private_operation

    with private_operation(private_dir):
        if not has_vault(private_dir):
            return _create_archive(
                private_dir, protected_backup_paths=protected_backup_paths
            )
        with open_active_vault(private_dir) as database:
            return backup_open_vault(
                private_dir, database, protected_backup_paths=protected_backup_paths
            )


def backup_open_vault(
    private_dir: Path,
    database: Connection,
    *,
    protected_backup_paths: tuple[Path, ...] = (),
) -> Path:
    """Back up a vault while its caller holds the operation lock."""
    import json

    from zata_ops.vault.active import DATABASE_NAME, KEY_PACKAGE_NAME, MARKER_NAME
    from zata_ops.vault.store import export_snapshot, open_database, verify_database
    from zata_ops.vault.unlock import VaultError, recipient_digest, unwrap_key

    marker_path = private_dir / MARKER_NAME
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    from zata_ops.vault.activation import LEGACY_FILES

    if any(os.path.lexists(private_dir / name) for name in LEGACY_FILES):
        raise VaultError("vault_legacy_sources_present")
    if marker.get("recipient_digest") != recipient_digest():
        raise VaultError("vault_backup_recipients_changed")
    key_path = private_dir / KEY_PACKAGE_NAME
    database_key = unwrap_key(key_path)
    with tempfile.TemporaryDirectory(prefix="zata-vault-backup-") as staging_name:
        staging = Path(staging_name)
        snapshot_path = staging / DATABASE_NAME
        export_snapshot(database, snapshot_path, database_key)
        with open_database(snapshot_path, database_key) as snapshot:
            verify_database(snapshot, marker["uuid"])
            if snapshot.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise VaultError("vault_snapshot_integrity_failed")
            cutoff = snapshot.execute(
                "SELECT COALESCE(max(sequence), 0) FROM config_changes"
            ).fetchone()[0]
        manifest_path = staging / "vault.manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "format": 1,
                    "uuid": marker["uuid"],
                    "schema_version": marker["schema_version"],
                    "cutoff": cutoff,
                    "sha256": {
                        name: _file_digest(source)
                        for name, source in (
                            (DATABASE_NAME, snapshot_path),
                            (KEY_PACKAGE_NAME, key_path),
                            (MARKER_NAME, marker_path),
                        )
                    },
                }
            ),
            encoding="utf-8",
        )
        return _create_archive(
            private_dir,
            protected_backup_paths=protected_backup_paths,
            substitutions={
                DATABASE_NAME: snapshot_path,
                manifest_path.name: manifest_path,
            },
        )


def _file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
