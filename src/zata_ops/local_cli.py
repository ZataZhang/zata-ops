"""Read-only commands for inspecting local CLI configuration."""

from __future__ import annotations

import json
from pathlib import Path
from shutil import which
from typing import Annotated

import typer

from zata_ops import __version__
from zata_ops.config import DEFAULT_PRIVATE_DIR, PRIVATE_DIR_ENV
from zata_ops.db._access import LocalDatabase, database_aliases
from zata_ops.db._alias_cli import alias_app
from zata_ops.inventory import load_inventory
from zata_ops.openbao import OpenBaoError
from zata_ops.private_credentials import credential_status
from zata_ops.remote_cli import run_service
from zata_ops.remote_inventory import RemoteInventory, remote_client
from zata_ops.services import load_services, summarize_services
from zata_ops.vault.active import has_vault, private_operation

PrivateDirOption = Annotated[
    Path,
    typer.Option(
        "--private-dir", envvar=PRIVATE_DIR_ENV, help="Private configuration directory."
    ),
]

service_app = typer.Typer(no_args_is_help=True, add_completion=False)
local_app = typer.Typer()
service_app.command("run")(run_service)
service_app.add_typer(
    alias_app, name="alias", help="Manage local database URL aliases."
)


def _emit_report(
    operation: str, report_fields: dict[str, object], *, exit_code: int = 0
) -> None:
    typer.echo(
        json.dumps(
            {"schema_version": 1, "operation": operation, **report_fields},
            ensure_ascii=False,
            indent=2,
        )
    )
    if exit_code:
        raise typer.Exit(code=exit_code)


def _query_service_registry(
    operation: str, private_dir: Path | None, name: str | None = None
) -> None:
    try:
        client = remote_client(local_override=private_dir is not None)
        if client is not None:
            snapshot = RemoteInventory.parse(client.read_inventory())
            records = [
                entry
                for entry in snapshot.services.services
                if name is None or entry.name == name
            ]
            if name is not None and not records:
                _emit_report(
                    operation,
                    {"status": "error", "reason": "service_not_found"},
                    exit_code=1,
                )
            summaries = summarize_services(records, {})
            for entry, summary in zip(records, summaries, strict=True):
                summary.pop("password_configured")
                summary.pop("password_env")
                summary.update(
                    credential_ref=entry.credential_ref,
                    credential_status="reference_registered",
                )
            _emit_report(
                operation,
                {
                    "status": "ok",
                    "services": summaries,
                    "inventory_version": snapshot.record.version,
                },
            )
            return
    except OpenBaoError as error:
        _emit_report(
            operation, {"status": "error", "reason": error.reason}, exit_code=2
        )

    selected_directory = (private_dir or DEFAULT_PRIVATE_DIR).expanduser()
    try:
        if not selected_directory.is_dir():
            raise ValueError("missing private directory")
        registry = load_services(
            selected_directory / "services.toml", enforce_permissions=False
        )
        selected_services = [
            service_entry
            for service_entry in registry.services
            if name is None or service_entry.name == name
        ]
        configured_credentials = credential_status(selected_directory / "secrets.env")
        aliases = database_aliases(selected_directory, registry.services)
        alias_summaries = []
        for alias, reference in aliases.items():
            if name is not None and alias != name:
                continue
            summary_fields = {
                "name": alias,
                "type": "database_url",
                "password_env": reference,
                "password_configured": configured_credentials.get(reference, False),
            }
            if name is not None and summary_fields["password_configured"]:
                endpoint = LocalDatabase.resolve(selected_directory, name).connection
                summary_fields.update(
                    type=endpoint.engine,
                    host=endpoint.host,
                    port=endpoint.port,
                    database=endpoint.database,
                    username=endpoint.username,
                )
            alias_summaries.append(summary_fields)
    except (OSError, ValueError):
        _emit_report(
            operation,
            {"status": "error", "reason": "invalid_service_configuration"},
            exit_code=2,
        )
        return
    if name is not None and not selected_services and not alias_summaries:
        _emit_report(
            operation, {"status": "error", "reason": "service_not_found"}, exit_code=1
        )
        return
    summaries = (
        summarize_services(selected_services, configured_credentials) + alias_summaries
    )
    _emit_report(operation, {"status": "ok", "services": summaries})


@service_app.command("list")
def _list_services(
    private_dir: Annotated[
        Path | None, typer.Option("--private-dir", envvar=PRIVATE_DIR_ENV)
    ] = None,
) -> None:
    """List registered services and their credential status."""
    _query_service_registry("service.list", private_dir)


@service_app.command("show")
def _show_service(
    name: str,
    private_dir: Annotated[
        Path | None, typer.Option("--private-dir", envvar=PRIVATE_DIR_ENV)
    ] = None,
) -> None:
    """Show the service matching an exact name."""
    _query_service_registry("service.show", private_dir, name)


@local_app.command("doctor")
def _doctor(private_dir: PrivateDirOption = DEFAULT_PRIVATE_DIR) -> None:
    """Check local configuration and SSH availability without connecting."""
    selected_directory = private_dir.expanduser().absolute()
    inventory_path = selected_directory / "servers.toml"
    services_path = selected_directory / "services.toml"
    checks = {"servers.toml": "ok", "services.toml": "ok", "ssh": "ok"}

    try:
        load_inventory(inventory_path)
    except FileNotFoundError:
        checks["servers.toml"] = "missing"
    except (OSError, ValueError):
        checks["servers.toml"] = "invalid"

    try:
        with private_operation(selected_directory):
            if (
                not has_vault(selected_directory)
                and not services_path.exists()
                and not services_path.is_symlink()
            ):
                checks["services.toml"] = "optional_missing"
            else:
                load_services(services_path, enforce_permissions=False)
    except (OSError, ValueError):
        checks["services.toml"] = "invalid"

    if which("ssh") is None:
        checks["ssh"] = "missing"

    exit_code = int(
        any(check not in {"ok", "optional_missing"} for check in checks.values())
    )
    _emit_report(
        "doctor",
        {
            "version": __version__,
            "private_dir": str(selected_directory),
            "status": "error" if exit_code else "ok",
            "checks": checks,
        },
        exit_code=exit_code,
    )
