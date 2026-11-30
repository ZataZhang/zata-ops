"""List local credential metadata without displaying secret values."""

from __future__ import annotations

import json
import sys

import typer

from zata_ops.config import DEFAULT_PRIVATE_DIR
from zata_ops.local_cli import PrivateDirOption
from zata_ops.private_credentials import (
    SECRET_NAME,
    credential_status,
    validate_private_directory,
)
from zata_ops.services import load_services
from zata_ops.vault.access import audited_credential
from zata_ops.vault.active import has_vault, open_active_vault, private_operation
from zata_ops.vault.clipboard import clipboard_command, copy_to_clipboard
from zata_ops.vault.unlock import VaultError

secret_app = typer.Typer(no_args_is_help=True, add_completion=False)


@secret_app.command("list")
def _list_credentials(
    private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR,
    names_only: bool = typer.Option(False, "--names-only"),
) -> None:
    directory = private_dir.expanduser()
    try:
        with private_operation(directory):
            if has_vault(directory):
                with open_active_vault(directory) as database:
                    credential_rows = database.execute(
                        "SELECT e.name, r.version, c.occurred_at FROM config_entries e "
                        "JOIN config_revisions r ON r.revision_id = e.current_revision_id "
                        "JOIN config_changes c ON c.change_id = r.change_id "
                        "WHERE e.kind = 'credential' AND r.deleted = 0 ORDER BY e.name"
                    ).fetchall()
                    service_rows = (
                        database.execute(
                            "SELECT e.name, json_extract(r.payload, '$.password_env') "
                            "FROM config_entries e JOIN config_revisions r "
                            "ON r.revision_id = e.current_revision_id "
                            "WHERE e.kind = 'service' AND r.deleted = 0 ORDER BY e.name"
                        ).fetchall()
                        if not names_only
                        else []
                    )
                _emit_credentials(credential_rows, service_rows, names_only=names_only)
                return
            validate_private_directory(directory)
            credential_rows = [
                (name, None, None)
                for name in sorted(credential_status(directory / "secrets.env"))
            ]
            if names_only:
                _emit_credentials(credential_rows, [], names_only=True)
                return

            registry = load_services(directory / "services.toml")
            _emit_credentials(
                credential_rows,
                [(service.name, service.password_env) for service in registry.services],
                names_only=False,
            )
    except VaultError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except (OSError, ValueError):
        typer.echo(
            "Credential operation failed; check the private directory. Values hidden.",
            err=True,
        )
        raise typer.Exit(1) from None


def _emit_credentials(
    credential_rows: list[tuple[str, int | None, str | None]],
    service_rows: list[tuple[str, str]],
    *,
    names_only: bool,
) -> None:
    if names_only:
        typer.echo(
            "\n".join(name for name, _, _ in credential_rows)
            if credential_rows
            else "尚未保存凭据。登记数据库或服务请运行 just service-add。"
        )
        return
    services_by_credential: dict[str, list[str]] = {}
    for service_name, credential_name in service_rows:
        services_by_credential.setdefault(credential_name, []).append(service_name)
    typer.echo(
        json.dumps(
            [
                {
                    "name": name,
                    "services": sorted(services_by_credential.get(name, [])),
                    "version": version,
                    "updated_at": updated_at,
                }
                for name, version, updated_at in credential_rows
            ],
            ensure_ascii=False,
            indent=2,
        )
    )


@secret_app.command("copy")
def _copy_credential(
    name: str, private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR
) -> None:
    try:
        if not SECRET_NAME.fullmatch(name):
            raise VaultError("vault_invalid_credential_name")
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise VaultError("vault_copy_requires_interactive_terminal")
        directory = private_dir.expanduser()
        with open_active_vault(directory) as database:
            arguments = clipboard_command()
            if not typer.confirm(f"Copy the current value of {name}?", err=True):
                raise typer.Exit(2)
            with audited_credential(database, name, action="clipboard_copy") as value:
                copy_to_clipboard(arguments, value)
    except VaultError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    except OSError:
        typer.echo("vault_clipboard_or_store_unavailable", err=True)
        raise typer.Exit(1) from None
    typer.echo(
        "Copied. System clipboard history or synchronization may retain the value."
    )
