"""Store private credentials and resolve their local status safely."""

from __future__ import annotations

import getpass
import os
import re
import subprocess
import sys
import tempfile
import warnings
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values, set_key

from zata_ops.private_config_backup import create_backup

SECRET_NAME = re.compile(r"[A-Z][A-Z0-9_]*\Z")


def credential_status(secret_path: Path) -> dict[str, bool]:
    """Return configured status by reference without exposing secret values."""
    from zata_ops.vault.active import has_vault, open_active_vault, private_operation

    operation = (
        private_operation(secret_path.parent)
        if secret_path.name == "secrets.env"
        else nullcontext()
    )
    with operation:
        if has_vault(secret_path.parent):
            with open_active_vault(secret_path.parent) as database:
                rows = database.execute(
                    "SELECT e.name FROM config_entries e JOIN config_revisions r "
                    "ON r.revision_id = e.current_revision_id "
                    "WHERE e.kind = 'credential' AND r.deleted = 0"
                ).fetchall()
                return dict.fromkeys((name for (name,) in rows), True)
        if secret_path.is_symlink():
            raise ValueError("symlink credential file")
        if not secret_path.exists():
            return {}
        stored_credentials = dotenv_values(
            secret_path, interpolate=False, encoding="utf-8"
        )
        return {
            credential_name: bool(credential_value)
            for credential_name, credential_value in stored_credentials.items()
            if SECRET_NAME.fullmatch(credential_name)
        }


def validate_private_directory(private_dir: Path) -> None:
    """Require an ignored, untracked private directory within this checkout."""
    repository_result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path.cwd(),
        capture_output=True,
        check=False,
        text=True,
    )
    if repository_result.returncode != 0:
        raise ValueError("current directory is not inside a Git checkout")
    repository_root = Path(repository_result.stdout.strip()).resolve()
    absolute_directory = private_dir.absolute()
    if any(
        parent.is_symlink()
        for parent in (absolute_directory, *absolute_directory.parents)
    ):
        raise ValueError("symlink path")
    resolved_directory = absolute_directory.resolve()
    relative_directory = resolved_directory.relative_to(repository_root)
    ignored_result = subprocess.run(
        [
            "git",
            "check-ignore",
            "--quiet",
            "--",
            str(relative_directory / "secrets.env"),
        ],
        cwd=repository_root,
        capture_output=True,
        check=False,
    )
    tracked_result = subprocess.run(
        ["git", "ls-files", "--", str(relative_directory)],
        cwd=repository_root,
        capture_output=True,
        check=False,
    )
    if (
        ignored_result.returncode != 0
        or tracked_result.returncode != 0
        or tracked_result.stdout
    ):
        raise ValueError("private directory must be ignored and untracked")
    resolved_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    resolved_directory.chmod(0o700)
    secret_path = resolved_directory / "secrets.env"
    if secret_path.is_symlink():
        raise ValueError("symlink credential file")
    if secret_path.exists():
        secret_path.chmod(0o600)


@dataclass(frozen=True)
class CredentialWriteState:
    """Identify the activation and precise revision presented before input."""

    activation: bytes | None
    revision: str | None


def credential_write_state(secret_path: Path, name: str) -> CredentialWriteState:
    """Capture an optimistic write state without returning credential contents."""
    from zata_ops.vault.active import (
        activation_marker,
        open_active_vault,
        private_operation,
    )

    with private_operation(secret_path.parent):
        marker = activation_marker(secret_path.parent)
        if marker is None:
            return CredentialWriteState(None, None)
        with open_active_vault(secret_path.parent) as database:
            row = database.execute(
                "SELECT current_revision_id FROM config_entries WHERE kind='credential' AND name=?",
                (name,),
            ).fetchone()
        return CredentialWriteState(marker, row[0] if row else None)


def store_secret(
    secret_path: Path,
    name: str,
    value: str,
    *,
    expected: CredentialWriteState | None = None,
) -> None:
    """Back up private configuration and write a secret to the active store."""
    from zata_ops.vault.active import private_operation

    with private_operation(secret_path.parent):
        if expected is not None and expected != credential_write_state(
            secret_path, name
        ):
            raise ValueError("credential changed during input; retry")
        _store_secret(secret_path, name, value)


def _store_secret(secret_path: Path, name: str, value: str) -> None:
    """Back up existing private configuration and atomically store a secret.

    Args:
        secret_path: Local dotenv file.
        name: Valid environment variable name.
        value: Single-line credential value.

    Raises:
        OSError: Backup or atomic write fails.
        ValueError: Reference or value is invalid.
    """
    if not SECRET_NAME.fullmatch(name):
        raise ValueError("invalid credential name")
    if not value or any(character in value for character in "\r\n\x00"):
        raise ValueError("invalid credential value")
    from zata_ops.vault.active import has_vault

    if has_vault(secret_path.parent):
        _write_vault_credential(secret_path.parent, name, value)
        return
    private_dir = secret_path.parent
    existing_files = [
        configuration_path
        for configuration_path in private_dir.iterdir()
        if configuration_path.name not in {"backups", ".copy-reminder", ".vault.lock"}
    ]
    if existing_files:
        create_backup(private_dir)
    temporary_descriptor, temporary_name = tempfile.mkstemp(
        prefix=".secret-", dir=private_dir
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(temporary_descriptor, "w", encoding="utf-8") as secret_file:
            if secret_path.exists():
                secret_file.write(secret_path.read_text(encoding="utf-8"))
        set_key(temporary_path, name, value, quote_mode="always", encoding="utf-8")
        temporary_path.chmod(0o600)
        temporary_path.replace(secret_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def remove_secret(secret_path: Path, name: str) -> None:
    """Back up private configuration and delete a secret from the active store."""
    from zata_ops.vault.active import private_operation

    with private_operation(secret_path.parent):
        _remove_secret(secret_path, name)


def _remove_secret(secret_path: Path, name: str) -> None:
    """Back up private configuration and atomically remove one credential.

    Args:
        secret_path: Local dotenv file.
        name: Valid environment variable name.

    Raises:
        OSError: Backup or atomic write fails.
        ValueError: Reference is invalid or the credential file is a symlink.
    """
    if not SECRET_NAME.fullmatch(name):
        raise ValueError("invalid credential name")
    from zata_ops.vault.active import has_vault

    if has_vault(secret_path.parent):
        _write_vault_credential(secret_path.parent, name, None)
        return
    if secret_path.is_symlink():
        raise ValueError("symlink credential file")
    if not secret_path.exists():
        return
    source_text = secret_path.read_text(encoding="utf-8")
    assignment_pattern = re.compile(
        rf"(?m)^[ \t]*(?:export[ \t]+)?{re.escape(name)}[ \t]*=.*(?:\r?\n|$)"
    )
    updated_text, removed_count = assignment_pattern.subn("", source_text)
    if not removed_count:
        return
    private_dir = secret_path.parent
    existing_files = [
        configuration_path
        for configuration_path in private_dir.iterdir()
        if configuration_path.name not in {"backups", ".copy-reminder", ".vault.lock"}
    ]
    if existing_files:
        create_backup(private_dir)
    temporary_descriptor, temporary_name = tempfile.mkstemp(
        prefix=".secret-", dir=private_dir
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(temporary_descriptor, "w", encoding="utf-8") as secret_file:
            secret_file.write(updated_text)
        temporary_path.chmod(0o600)
        temporary_path.replace(secret_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _write_vault_credential(directory: Path, name: str, value: str | None) -> None:
    from zata_ops.private_config_backup import backup_open_vault
    from zata_ops.vault.active import open_active_vault
    from zata_ops.vault.revisions import RevisionWrite, apply_change, current_revision
    from zata_ops.vault.validation import validate_replacement

    with open_active_vault(directory) as database:
        current = current_revision(database, "credential", name)
        if (current.payload if current else None) == value:
            return
        write = validate_replacement(
            database,
            RevisionWrite(
                "credential",
                name,
                current.revision_id if current else None,
                value,
            ),
        )
        backup_open_vault(directory, database)
        apply_change(
            database,
            [write],
            source="secret",
            action="delete" if value is None else "set",
        )


def read_hidden_secret(prompt: str) -> str:
    """Read a secret without falling back to echoed input.

    Args:
        prompt: Explanation displayed before hidden input.

    Returns:
        User-entered value.

    Raises:
        ValueError: Input is not an interactive terminal.
        getpass.GetPassWarning: Hidden input is unavailable.
    """
    if not sys.stdin.isatty():
        raise ValueError("hidden input requires a terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def local_credential(directory: Path, name: str) -> str:
    """Resolve one local secret and record vault delivery without exporting it.

    Args:
        directory: Selected local private directory.
        name: Exact reference from the local inventory.

    Returns:
        The selected credential for use inside a trusted command.
    """
    from zata_ops.vault.access import audited_credential
    from zata_ops.vault.active import has_vault, open_active_vault, private_operation

    if not SECRET_NAME.fullmatch(name):
        raise ValueError("invalid credential reference")
    with private_operation(directory):
        if has_vault(directory):
            with open_active_vault(directory) as database:
                with audited_credential(database, name, action="database") as value:
                    return value
        validate_private_directory(directory)
        values = dotenv_values(
            directory / "secrets.env", interpolate=False, encoding="utf-8"
        )
        selected = values.get(name)
        if not selected:
            raise ValueError("missing credential")
        return selected
