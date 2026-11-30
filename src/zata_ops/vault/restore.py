"""Validate and apply encrypted vault archives with crash recovery."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from zata_ops.private_config_backup import (
    _create_archive,
    _list_configuration_files,
    backup_open_vault,
)
from zata_ops.vault.active import (
    DATABASE_NAME,
    KEY_PACKAGE_NAME,
    MARKER_NAME,
    SWITCH_NAME,
    VAULT_FILES,
    has_vault,
    operation_lock,
)
from zata_ops.vault.activation import LEGACY_FILES, sync_directory
from zata_ops.vault.revisions import RevisionWrite
from zata_ops.vault.store import SCHEMA_VERSION, open_database, verify_database
from zata_ops.vault.unlock import VaultError, unwrap_key
from zata_ops.vault.validation import validate_replacement

MANIFEST_NAME = "vault.manifest.json"
RECOVERY_NAME = ".vault-restore"


def validate_snapshot(staging: Path) -> int:
    """Authenticate the staged database key and verify the snapshot manifest."""
    if any(os.path.lexists(staging / name) for name in LEGACY_FILES):
        raise VaultError("vault_snapshot_contains_legacy_sources")
    try:
        manifest = json.loads((staging / MANIFEST_NAME).read_text(encoding="utf-8"))
        marker = json.loads((staging / MARKER_NAME).read_text(encoding="utf-8"))
        if (
            manifest["format"] != 1
            or manifest["uuid"] != marker["uuid"]
            or marker.get("store") != "vault"
            or marker.get("schema_version") != SCHEMA_VERSION
            or manifest.get("schema_version") != SCHEMA_VERSION
        ):
            raise VaultError("vault_snapshot_manifest_invalid")
        for name in VAULT_FILES:
            with (staging / name).open("rb") as stream:
                if (
                    hashlib.file_digest(stream, "sha256").hexdigest()
                    != manifest["sha256"][name]
                ):
                    raise VaultError("vault_snapshot_digest_mismatch")
        with open_database(
            staging / DATABASE_NAME, unwrap_key(staging / KEY_PACKAGE_NAME)
        ) as database:
            verify_database(database, marker["uuid"])
            if database.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise VaultError("vault_snapshot_integrity_failed")
            if database.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise VaultError("vault_snapshot_reference_error")
            active_revisions = database.execute(
                "SELECT e.kind, e.name, r.revision_id, r.payload "
                "FROM config_entries e JOIN config_revisions r ON r.revision_id = e.current_revision_id "
                "WHERE r.deleted = 0"
            ).fetchall()
            for kind, name, revision_id, payload in active_revisions:
                validate_replacement(
                    database,
                    RevisionWrite(kind, name, revision_id, json.loads(payload)),
                )
            cutoff = database.execute(
                "SELECT COALESCE(max(sequence), 0) FROM config_changes"
            ).fetchone()[0]
            if cutoff != manifest["cutoff"]:
                raise VaultError("vault_snapshot_cutoff_mismatch")
        return cutoff
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
        raise VaultError("vault_snapshot_manifest_invalid") from None


def restore_snapshot(
    directory: Path, staging: Path, *, merge: bool, source_archive: Path
) -> Path | None:
    """Install a validated snapshot and preserve the destination for rollback."""
    if sys.platform not in {"darwin", "linux"}:
        raise VaultError("vault_platform_unsupported")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with operation_lock(directory):
        from zata_ops.vault.activation import recover_initialization

        recover_initialization(directory)
        replacing_vault = has_vault(directory)
        replacement_names = {
            path.name for path in staging.iterdir() if path.name != MANIFEST_NAME
        }
        if replacement_names.intersection(LEGACY_FILES):
            raise VaultError("vault_snapshot_contains_legacy_sources")
        if merge and replacing_vault:
            replacement_names.difference_update(VAULT_FILES)
        if (
            merge
            and not replacing_vault
            and any(os.path.lexists(directory / name) for name in LEGACY_FILES)
        ):
            raise VaultError("vault_merge_requires_empty_legacy_sources")
        if merge:
            _list_configuration_files(directory)
            for name in tuple(replacement_names):
                current_path, staged_path = directory / name, staging / name
                if not os.path.lexists(current_path):
                    continue
                if current_path.is_dir() and staged_path.is_dir():
                    with tempfile.TemporaryDirectory(dir=staging) as merged_name:
                        merged = Path(merged_name) / "merged"
                        shutil.copytree(current_path, merged)
                        changed = False
                        for incoming in staged_path.rglob("*"):
                            if not incoming.is_file():
                                continue
                            target = merged / incoming.relative_to(staged_path)
                            if target.exists() or any(
                                ancestor.is_file()
                                for ancestor in target.parents
                                if ancestor != merged
                            ):
                                continue
                            target.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(incoming, target)
                            changed = True
                        if changed:
                            shutil.rmtree(staged_path)
                            merged.replace(staged_path)
                            continue
                replacement_names.remove(name)
        current_names = {
            path.name
            for path in directory.iterdir()
            if path.name not in {"backups", ".copy-reminder", ".vault.lock"}
        }
        if not merge:
            affected = current_names | replacement_names
        else:
            affected = replacement_names
        if not affected:
            return None

        safety_backup = None
        if replacing_vault:
            from zata_ops.vault.active import open_verified_vault

            with open_verified_vault(directory) as database:
                safety_backup = backup_open_vault(
                    directory, database, protected_backup_paths=(source_archive,)
                )
        elif current_names:
            safety_backup = _create_archive(
                directory, protected_backup_paths=(source_archive,)
            )

        if MARKER_NAME in replacement_names:
            marker_path = staging / MARKER_NAME
            marker = json.loads(marker_path.read_text(encoding="utf-8"))
            marker["activation_id"] = uuid4().hex
            marker["cleanup_pending"] = False
            marker_path.write_text(json.dumps(marker), encoding="utf-8")
            manifest = json.loads((staging / MANIFEST_NAME).read_text(encoding="utf-8"))
            key = unwrap_key(staging / KEY_PACKAGE_NAME)
            with open_database(staging / DATABASE_NAME, key) as database, database:
                database.execute(
                    "INSERT INTO config_changes (change_id, occurred_at, actor, source, action) "
                    "VALUES (?, ?, ?, ?, 'restore')",
                    (
                        uuid4().hex,
                        datetime.now(timezone.utc).isoformat(),
                        str(os.getuid()),
                        f"archive_cutoff:{manifest['cutoff']}",
                    ),
                )

        _switch_files(directory, staging, affected, replacement_names)
        return safety_backup


def _switch_files(
    directory: Path, staging: Path, affected: set[str], replacements: set[str]
) -> None:
    recovery = directory / "backups" / RECOVERY_NAME
    recovery.parent.mkdir(mode=0o700, exist_ok=True)
    if recovery.parent.is_symlink() or recovery.is_symlink():
        raise VaultError("vault_restore_invalid_recovery_path")
    if recovery.exists():
        shutil.rmtree(recovery)
    recovery.mkdir(mode=0o700)
    previous = recovery / "previous"
    next_state = recovery / "next"
    previous.mkdir(mode=0o700)
    next_state.mkdir(mode=0o700)
    for name in replacements:
        source = staging / name
        if source.is_dir():
            shutil.copytree(source, next_state / name)
        else:
            shutil.copyfile(source, next_state / name)
            (next_state / name).chmod(0o600)
    for root, _, files in os.walk(next_state, topdown=False):
        root_path = Path(root)
        root_path.chmod(0o700)
        for filename in files:
            path = root_path / filename
            path.chmod(0o600)
            with path.open("rb") as stream:
                os.fsync(stream.fileno())
        sync_directory(root_path)
    sync_directory(recovery)
    sync_directory(recovery.parent)
    journal = directory / SWITCH_NAME
    initial_names = sorted(
        name for name in affected if os.path.lexists(directory / name)
    )
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=".vault-journal-", delete=False
    ) as stream:
        journal_stage = Path(stream.name)
        stream.write(
            json.dumps(
                {
                    "type": "restore",
                    "affected": sorted(affected),
                    "original": initial_names,
                }
            ).encode()
        )
        stream.flush()
        os.fsync(stream.fileno())
    journal_stage.replace(journal)
    sync_directory(directory)
    try:
        for name in sorted(affected):
            if name in initial_names:
                (directory / name).replace(previous / name)
                sync_directory(previous)
                sync_directory(directory)
            if name in replacements:
                (next_state / name).replace(directory / name)
                sync_directory(next_state)
                sync_directory(directory)
        journal.unlink()
        sync_directory(directory)
    except BaseException:
        if journal.exists():
            recover_restore(directory, journal.read_text(encoding="utf-8"))
        raise
    shutil.rmtree(recovery)


def recover_restore(directory: Path, journal_text: str) -> None:
    """Restore the old root entries after an interrupted uncommitted switch."""
    try:
        journal = json.loads(journal_text)
        affected = journal["affected"]
        original = journal["original"]
        if (
            journal["type"] != "restore"
            or not isinstance(affected, list)
            or not isinstance(original, list)
            or any(
                not isinstance(name, str)
                or not name
                or Path(name).name != name
                or name
                in {".", "..", "backups", SWITCH_NAME, ".vault.lock", ".copy-reminder"}
                for name in affected
            )
            or not set(original).issubset(affected)
        ):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise VaultError("vault_switch_incomplete") from None
    recovery = directory / "backups" / RECOVERY_NAME
    previous = recovery / "previous"
    if any(
        path.is_symlink() or not path.is_dir()
        for path in (recovery.parent, recovery, previous)
    ):
        raise VaultError("vault_switch_incomplete")
    for name in affected:
        destination = directory / name
        original_path = previous / name
        if name in original and not os.path.lexists(original_path):
            continue
        if destination.is_dir() and not destination.is_symlink():
            shutil.rmtree(destination)
        else:
            destination.unlink(missing_ok=True)
        if name in original:
            original_path.replace(destination)
        sync_directory(directory)
        sync_directory(previous)
    (directory / SWITCH_NAME).unlink()
    sync_directory(directory)
    shutil.rmtree(recovery)
