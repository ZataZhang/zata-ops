"""Inspect an active local vault through the installed CLI."""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager
from urllib.parse import urlsplit

import typer

from zata_ops.config import DEFAULT_PRIVATE_DIR
from zata_ops.local_cli import PrivateDirOption
from zata_ops.private_credentials import validate_private_directory
from zata_ops.vault.activation import initialize_vault
from zata_ops.vault.active import MARKER_NAME, has_vault, open_active_vault
from zata_ops.vault.migration import migrate_directory
from zata_ops.vault.unlock import VaultError
from zata_ops.vault.validation import VaultReferenceError
from zata_ops.vault.writes import WriteRequest, preview_or_apply

vault_app = typer.Typer(no_args_is_help=True, add_completion=False)


@contextmanager
def _handle_errors():
    try:
        yield
    except VaultError as error:
        if isinstance(error, VaultReferenceError):
            typer.echo(json.dumps({"references": error.references}, ensure_ascii=False))
        typer.echo(str(error), err=True)
        code = (
            2
            if str(error)
            in {
                "vault_version_conflict",
                "vault_object_already_exists",
                "vault_object_is_referenced",
                "vault_missing_reference",
                "vault_confirm_local_secret_restore_required",
            }
            else 1
        )
        raise typer.Exit(code) from None
    except (OSError, ValueError):
        typer.echo("vault_storage_unavailable", err=True)
        raise typer.Exit(1) from None


@vault_app.command("init")
def _init(private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR) -> None:
    directory = private_dir.expanduser()
    with _handle_errors():
        if sys.platform not in {"darwin", "linux"}:
            raise VaultError("vault_platform_unsupported")
        validate_private_directory(directory)
        initialize_vault(directory)
    typer.echo(
        "Vault initialized. Keep a matching age identity separately from backups."
    )


@vault_app.command("migrate")
def _migrate(
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
    apply: bool = typer.Option(False, "--apply"),
) -> None:
    directory = private_dir.expanduser()
    with _handle_errors():
        if sys.platform not in {"darwin", "linux"}:
            raise VaultError("vault_platform_unsupported")
        if apply:
            validate_private_directory(directory)
        outcome = migrate_directory(directory, apply=apply)
    typer.echo(json.dumps(outcome))


@vault_app.command("status")
def _status(private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR) -> None:
    directory = private_dir.expanduser()
    if not has_vault(directory):
        typer.echo(json.dumps({"mode": "file"}))
        return
    with _handle_errors(), open_active_vault(directory) as database:
        vault_id, schema_version = database.execute(
            "SELECT uuid, schema_version FROM vault_meta WHERE singleton = 1"
        ).fetchone()
        marker = json.loads((directory / MARKER_NAME).read_text(encoding="utf-8"))
    typer.echo(
        json.dumps(
            {
                "mode": "vault",
                "uuid": vault_id,
                "schema_version": schema_version,
                "unlocked": True,
                "cleanup_pending": bool(marker.get("cleanup_pending")),
            }
        )
    )


@vault_app.command("history")
def _history(
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
    kind: str | None = typer.Option(None),
    name: str | None = typer.Option(None),
    after: int = typer.Option(0, min=0),
    limit: int = typer.Option(50, min=1, max=200),
) -> None:
    with _handle_errors(), open_active_vault(private_dir.expanduser()) as database:
        changes = database.execute(
            "SELECT c.sequence FROM config_changes c WHERE c.sequence > ? "
            "AND ((? IS NULL AND ? IS NULL AND c.action = 'restore') OR "
            "EXISTS (SELECT 1 FROM config_revisions r JOIN config_entries e "
            "ON e.entry_id = r.entry_id WHERE r.change_id = c.change_id "
            "AND (? IS NULL OR e.kind = ?) AND (? IS NULL OR e.name = ?))) "
            "ORDER BY c.sequence LIMIT ?",
            (after, kind, name, kind, kind, name, name, limit + 1),
        ).fetchall()
        events = []
        for (sequence,) in changes[:limit]:
            rows = database.execute(
                "SELECT c.sequence, c.change_id, c.occurred_at, c.actor, c.source, c.action, "
                "e.kind, e.name, r.version, r.deleted, "
                "CASE WHEN e.kind != 'credential' THEN r.payload END, "
                "CASE WHEN e.kind != 'credential' THEN prior.payload END "
                "FROM config_changes c LEFT JOIN config_revisions r ON r.change_id = c.change_id "
                "LEFT JOIN config_entries e ON e.entry_id = r.entry_id "
                "LEFT JOIN config_revisions prior ON prior.entry_id = r.entry_id "
                "AND prior.version = r.version - 1 WHERE c.sequence = ? "
                "AND (? IS NULL OR e.kind = ?) AND (? IS NULL OR e.name = ?) "
                "ORDER BY e.kind, e.name",
                (sequence, kind, kind, name, name),
            ).fetchall()
            for row in rows:
                event = dict(
                    zip(
                        (
                            "sequence",
                            "change_id",
                            "occurred_at",
                            "actor",
                            "source",
                            "action",
                            "kind",
                            "name",
                            "version",
                            "deleted",
                        ),
                        row[:10],
                    )
                )
                event["occurred_at_local"] = (
                    datetime.fromisoformat(event["occurred_at"])
                    .astimezone()
                    .isoformat()
                )
                if event["version"] is not None:
                    event["previous_version"] = event["version"] - 1 or None
                if event["kind"] == "credential":
                    event["changed_fields"] = ["credential"]
                elif event["kind"] is not None:
                    latest = json.loads(row[10] or "null") or {}
                    previous = json.loads(row[11] or "null") or {}
                    event["changed_fields"] = [
                        field
                        for field in sorted(latest.keys() | previous.keys())
                        if latest.get(field) != previous.get(field)
                    ]
                events.append(event)
    typer.echo(
        json.dumps(
            {
                "revisions": events,
                "next_after": changes[limit - 1][0] if len(changes) > limit else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


@vault_app.command("access-log")
def _access_log(
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
    name: str | None = typer.Option(None),
    after: int = typer.Option(0, min=0),
    limit: int = typer.Option(50, min=1, max=200),
) -> None:
    with _handle_errors(), open_active_vault(private_dir.expanduser()) as database:
        events = database.execute(
            "SELECT a.sequence, a.operation_id, a.occurred_at, a.action, a.outcome, "
            "e.name, r.version, a.actor_uid FROM credential_access_events a "
            "JOIN config_revisions r ON r.revision_id = a.revision_id "
            "JOIN config_entries e ON e.entry_id = r.entry_id "
            "WHERE a.sequence > ? AND (? IS NULL OR e.name = ?) "
            "ORDER BY a.sequence LIMIT ?",
            (after, name, name, limit + 1),
        ).fetchall()
    fields = (
        "sequence",
        "operation_id",
        "occurred_at",
        "action",
        "outcome",
        "name",
        "version",
        "actor_uid",
    )
    typer.echo(
        json.dumps(
            {
                "events": [dict(zip(fields, event)) for event in events[:limit]],
                "next_after": events[limit - 1][0] if len(events) > limit else None,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


@vault_app.command("diff")
def _diff(
    kind: str,
    name: str,
    from_version: int = typer.Option(..., "--from", min=1),
    to_version: int = typer.Option(..., "--to", min=1),
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
) -> None:
    with _handle_errors(), open_active_vault(private_dir.expanduser()) as database:
        revisions = dict(
            database.execute(
                "SELECT r.version, CASE WHEN e.kind = 'credential' THEN NULL ELSE r.payload END "
                "FROM config_entries e JOIN config_revisions r ON r.entry_id = e.entry_id "
                "WHERE e.kind = ? AND e.name = ? AND r.version IN (?, ?)",
                (kind, name, from_version, to_version),
            ).fetchall()
        )
        if from_version not in revisions or to_version not in revisions:
            raise VaultError("vault_revision_not_found")
        result = {"kind": kind, "name": name, "from": from_version, "to": to_version}
        if kind == "credential":
            result["changed"] = from_version != to_version
        else:
            before = json.loads(revisions[from_version]) or {}
            after = json.loads(revisions[to_version]) or {}
            if not isinstance(before, dict) or not isinstance(after, dict):
                raise VaultError("vault_invalid_config_revision")
            result["fields"] = {
                field: {
                    "before": _public_field(field, before.get(field)),
                    "after": _public_field(field, after.get(field)),
                }
                for field in sorted(before.keys() | after.keys())
                if before.get(field) != after.get(field)
            }
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


def _public_field(field: str, value: object) -> object:
    if value is None:
        return None
    key = field.casefold()
    if key not in {"password_env", "credential_ref"} and any(
        part in key
        for part in ("password", "token", "secret", "private_key", "api_key")
    ):
        return "updated"
    if isinstance(value, dict):
        return {name: _public_field(name, nested) for name, nested in value.items()}
    if isinstance(value, list):
        return [_public_field(field, nested) for nested in value]
    if isinstance(value, str) and "://" in value:
        url = urlsplit(value)
        if url.username is not None or url.query or url.fragment:
            return "updated"
    return value


@vault_app.command("create")
def _create(
    kind: str,
    name: str,
    input_file: Path = typer.Option(...),
    apply: bool = typer.Option(False, "--apply"),
    write_guard: str | None = typer.Option(None),
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
) -> None:
    with _handle_errors():
        if kind == "credential":
            raise VaultError("vault_use_hidden_credential_input")
        payload = json.loads(input_file.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise VaultError("vault_invalid_object_payload")
        outcome = preview_or_apply(
            private_dir.expanduser(),
            WriteRequest(kind, name, "create", payload=payload, guard=write_guard),
            apply=apply,
        )
    typer.echo(json.dumps(outcome))


@vault_app.command("update")
def _update(
    kind: str,
    name: str,
    patch_file: Path = typer.Option(...),
    expected_version: int = typer.Option(..., min=1),
    apply: bool = typer.Option(False, "--apply"),
    write_guard: str | None = typer.Option(None),
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
) -> None:
    with _handle_errors():
        if kind == "credential":
            raise VaultError("vault_use_hidden_credential_input")
        patch = json.loads(patch_file.read_text(encoding="utf-8"))
        outcome = preview_or_apply(
            private_dir.expanduser(),
            WriteRequest(kind, name, "update", patch, expected_version, write_guard),
            apply=apply,
        )
    typer.echo(json.dumps(outcome))


@vault_app.command("delete")
def _delete(
    kind: str,
    name: str,
    expected_version: int = typer.Option(..., min=1),
    apply: bool = typer.Option(False, "--apply"),
    write_guard: str | None = typer.Option(None),
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
) -> None:
    with _handle_errors():
        outcome = preview_or_apply(
            private_dir.expanduser(),
            WriteRequest(
                kind,
                name,
                "delete",
                expected_version=expected_version,
                guard=write_guard,
            ),
            apply=apply,
        )
    typer.echo(json.dumps(outcome))


@vault_app.command("rollback")
def _rollback(
    kind: str,
    name: str,
    to_version: int = typer.Option(..., "--to", min=1),
    field: str | None = typer.Option(None),
    expected_version: int = typer.Option(..., min=1),
    apply: bool = typer.Option(False, "--apply"),
    write_guard: str | None = typer.Option(None),
    confirm_local_secret_restore: bool = typer.Option(
        False, "--confirm-local-secret-restore"
    ),
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
) -> None:
    with _handle_errors():
        outcome = preview_or_apply(
            private_dir.expanduser(),
            WriteRequest(
                kind,
                name,
                "rollback",
                expected_version=expected_version,
                guard=write_guard,
                restore_version=to_version,
                field=field,
                confirm_secret_restore=confirm_local_secret_restore,
            ),
            apply=apply,
        )
    typer.echo(json.dumps(outcome))
