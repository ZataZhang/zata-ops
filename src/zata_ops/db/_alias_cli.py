"""Manage local database URL references without copying credential values."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import tomlkit
import typer

from zata_ops.config import DEFAULT_PRIVATE_DIR, PRIVATE_DIR_ENV
from zata_ops.db._access import LocalDatabase, alias_document, validate_aliases
from zata_ops.private_config_backup import create_backup
from zata_ops.private_credentials import credential_status, validate_private_directory
from zata_ops.remote_inventory import ACTIVE_PROFILE
from zata_ops.services import load_services, write_private_metadata
from zata_ops.vault.active import has_vault, private_operation

alias_app = typer.Typer(no_args_is_help=True, add_completion=False)
Directory = Annotated[Path, typer.Option("--private-dir", envvar=PRIVATE_DIR_ENV)]
Preview = Annotated[
    bool, typer.Option("--dry-run", help="Validate without saving or connecting.")
]


@dataclass(frozen=True)
class _Change:
    action: str
    name: str = ""
    value: str = ""


def _execute(directory: Path, change: _Change, *, preview: bool = False) -> None:
    directory = directory.expanduser()
    operation = "service.alias." + change.action
    reason = "invalid_local_directory"
    try:
        if ACTIVE_PROFILE.get() is not None:
            reason = "remote_profile_unsupported"
            raise ValueError
        if not directory.is_dir():
            raise ValueError
        with private_operation(directory):
            if not has_vault(directory) and change.action != "list":
                validate_private_directory(directory)
            reason = "invalid_service_configuration"
            records = load_services(
                directory / "services.toml", enforce_permissions=False
            ).services
            document = alias_document(directory)
            aliases = document["aliases"]
            prior = aliases.unwrap()
            validate_aliases(
                prior, [] if change.action in {"remove", "rename", "set"} else records
            )
            status = credential_status(directory / "secrets.env")
            name = change.name
            if change.action != "list":
                target = change.value if change.action == "rename" else name
                if change.action != "add" and name not in aliases:
                    reason = "alias_not_found"
                    raise ValueError
                if change.action in {"add", "rename"}:
                    if (
                        not target.isprintable()
                        or target != target.strip()
                        or not target
                        or target.startswith("-")
                    ):
                        reason = "invalid_alias_name"
                        raise ValueError
                    if target in aliases:
                        reason = "alias_already_exists"
                        raise ValueError
                if change.action == "remove":
                    del aliases[name]
                elif change.action == "rename":
                    aliases[target] = aliases[name]
                    del aliases[name]
                else:
                    aliases[name] = change.value
                reason = "service_name_or_credential_conflict"
                validate_aliases(aliases, records)
                if change.action in {"add", "set"}:
                    reason = "credential_not_found"
                    if not status.get(change.value):
                        raise ValueError
                    reason = "invalid_database_url"
                    LocalDatabase.from_alias(directory, name, change.value)
                if not preview and prior != aliases.unwrap():
                    path = directory / "database-aliases.toml"
                    reason = "alias_write_failed"
                    serialized = tomlkit.dumps(document)
                    if tomlkit.loads(serialized).unwrap()["aliases"] != aliases:
                        raise ValueError
                    reason = "backup_failed"
                    create_backup(directory)
                    reason = "alias_write_failed"
                    write_private_metadata(path, serialized)
            report = {
                "operation": operation,
                "status": "ok",
                "dry_run": preview,
                "changed": prior != aliases.unwrap() and not preview,
                "aliases": [
                    {"name": key, "reference": ref, "configured": bool(status.get(ref))}
                    for key, ref in aliases.items()
                ],
            }
    except (OSError, ValueError, RuntimeError, tomlkit.exceptions.TOMLKitError):
        typer.echo(
            json.dumps({"operation": operation, "status": "error", "reason": reason})
        )
        raise typer.Exit(1) from None
    typer.echo(json.dumps(report, ensure_ascii=False))


@alias_app.command("list")
def _list(private_dir: Directory = DEFAULT_PRIVATE_DIR):
    """List local aliases and credential names only."""
    _execute(private_dir, _Change("list"))


@alias_app.command("add")
def _add(
    name: str,
    reference: str,
    dry_run: Preview = False,
    private_dir: Directory = DEFAULT_PRIVATE_DIR,
):
    """Bind a new alias to a saved database URL credential name."""
    _execute(private_dir, _Change("add", name, reference), preview=dry_run)


@alias_app.command("set")
def _set(
    name: str,
    reference: str,
    dry_run: Preview = False,
    private_dir: Directory = DEFAULT_PRIVATE_DIR,
):
    """Rebind an existing alias without modifying either credential."""
    _execute(private_dir, _Change("set", name, reference), preview=dry_run)


@alias_app.command("rename")
def _rename(
    name: str,
    new_name: str,
    dry_run: Preview = False,
    private_dir: Directory = DEFAULT_PRIVATE_DIR,
):
    """Rename an existing local alias, preserving its credential."""
    _execute(private_dir, _Change("rename", name, new_name), preview=dry_run)


@alias_app.command("remove")
def _remove(
    name: str, dry_run: Preview = False, private_dir: Directory = DEFAULT_PRIVATE_DIR
):
    """Remove only an alias. Its stored credential is retained."""
    _execute(private_dir, _Change("remove", name), preview=dry_run)
