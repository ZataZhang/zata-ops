"""Stage and publish a verified encrypted store into an empty private directory."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from uuid import uuid4

from zata_ops.private_config_backup import create_backup, open_backup_archive
from zata_ops.vault.active import (
    DATABASE_NAME,
    KEY_PACKAGE_NAME,
    MARKER_NAME,
    SWITCH_NAME,
    VAULT_FILES,
    has_vault,
    operation_lock,
)
from zata_ops.vault.revisions import RevisionWrite, apply_change
from zata_ops.vault.store import (
    SCHEMA_VERSION,
    initialize_database,
    open_database,
    verify_database,
)
from zata_ops.vault.unlock import (
    VaultError,
    create_key_package,
    recipient_digest,
    unwrap_key,
)

LEGACY_FILES = ("servers.toml", "services.toml", "deploy_targets.toml", "secrets.env")


def sync_directory(directory: Path) -> None:
    """Persist a directory entry change."""
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def initialize_vault(directory: Path) -> None:
    """Prepare and validate a recoverable vault before publishing the active group."""
    with operation_lock(directory):
        recover_initialization(directory)
        if has_vault(directory):
            raise VaultError("vault_already_initialized")
        if any(os.path.lexists(directory / name) for name in LEGACY_FILES):
            raise VaultError("vault_legacy_configuration_requires_migration")
        publish_new_vault(directory)


def publish_new_vault(
    directory: Path, baseline: list[RevisionWrite] | None = None
) -> None:
    """Rehearse restore and publish a new vault under the caller's lock."""
    with tempfile.TemporaryDirectory(prefix="zata-vault-init-") as staging_name:
        staging = Path(staging_name).resolve()
        database_key = create_key_package(staging / KEY_PACKAGE_NAME)
        vault_id = uuid4().hex
        with open_database(
            staging / DATABASE_NAME, database_key, create=True
        ) as database:
            initialize_database(database, vault_id)
            if baseline is not None:
                apply_change(database, baseline, source="migration", action="baseline")
        (staging / MARKER_NAME).write_text(
            json.dumps(
                {
                    "store": "vault",
                    "uuid": vault_id,
                    "schema_version": SCHEMA_VERSION,
                    "activation_id": uuid4().hex,
                    "recipient_digest": recipient_digest(),
                    "cleanup_pending": baseline is not None,
                }
            ),
            encoding="utf-8",
        )
        rehearsal = create_backup(staging)
        _check_rehearsal(staging, rehearsal, vault_id)
        _publish_initialization(directory, staging)


def _check_rehearsal(staging: Path, rehearsal: Path, vault_id: str) -> None:
    with tempfile.TemporaryDirectory(dir=staging / "backups") as rehearsal_name:
        restored = Path(rehearsal_name)
        with open_backup_archive(rehearsal) as archive:
            for name in (DATABASE_NAME, KEY_PACKAGE_NAME):
                source = archive.extractfile(name)
                if source is None:
                    raise VaultError("vault_rehearsal_missing_files")
                with source:
                    (restored / name).write_bytes(source.read())
        recovered_key = unwrap_key(restored / KEY_PACKAGE_NAME)
        with open_database(restored / DATABASE_NAME, recovered_key) as database:
            verify_database(database, vault_id)


def _publish_initialization(directory: Path, staging: Path) -> None:
    journal = directory / SWITCH_NAME
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=".vault-journal-", delete=False
    ) as stream:
        pending_journal = Path(stream.name)
        stream.write(b"initialize\n")
        stream.flush()
        os.fsync(stream.fileno())
    pending_journal.replace(journal)
    sync_directory(directory)
    try:
        for name in VAULT_FILES:
            destination = directory / name
            descriptor = os.open(
                destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
            )
            with os.fdopen(descriptor, "wb") as stream, (staging / name).open(
                "rb"
            ) as source:
                shutil.copyfileobj(source, stream)
                stream.flush()
                os.fsync(stream.fileno())
        sync_directory(directory)
        journal.unlink()
        sync_directory(directory)
    except BaseException:
        recover_initialization(directory)
        raise


def recover_initialization(directory: Path) -> None:
    """Roll back an interrupted publication before access while holding the lock."""
    journal = directory / SWITCH_NAME
    if not os.path.lexists(journal):
        recovery = directory / "backups" / ".vault-restore"
        if (
            not recovery.parent.is_symlink()
            and recovery.is_dir()
            and not recovery.is_symlink()
        ):
            shutil.rmtree(recovery)
            sync_directory(recovery.parent)
        return
    if journal.is_symlink() or not journal.is_file():
        raise VaultError("vault_switch_incomplete")
    journal_text = journal.read_text(encoding="utf-8")
    if journal_text != "initialize\n":
        from zata_ops.vault.restore import recover_restore

        recover_restore(directory, journal_text)
        return
    for name in VAULT_FILES:
        (directory / name).unlink(missing_ok=True)
    sync_directory(directory)
    journal.unlink()
    sync_directory(directory)
