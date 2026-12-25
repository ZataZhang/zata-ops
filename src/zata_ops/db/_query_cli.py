"""Database commands using local credentials and structured, redacted errors."""

import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Annotated

import typer

from zata_ops.config import DEFAULT_PRIVATE_DIR, PRIVATE_DIR_ENV
from zata_ops.db._access import LocalDatabase
from zata_ops.db._read import Probe, export_excel, read_rows, validate_query
from zata_ops.remote_inventory import ACTIVE_PROFILE

Tables = Annotated[
    list[str] | None, typer.Option("--table", help="Verify SELECT access, repeatable.")
]
Directory = Annotated[Path, typer.Option("--private-dir", envvar=PRIVATE_DIR_ENV)]

_HINTS = {
    "1045": "authentication_failed",
    "1044": "database_access_denied",
    "1142": "table_access_denied",
    "1146": "table_not_found",
    "2003": "connection_failed",
    "1064": "invalid_sql",
    "28P01": "authentication_failed",
    "42501": "permission_denied",
    "3D000": "database_not_found",
    "42P01": "table_not_found",
    "57014": "query_timeout",
}


@contextmanager
def _operation(name: str, directory: Path):
    probe = Probe()
    report = {"service": name, "checks": probe.checks}
    try:
        if ACTIVE_PROFILE.get() is not None:
            probe.stage = "remote_profile_unsupported"
            raise ValueError
        target = LocalDatabase.resolve(directory.expanduser(), name)
        report["engine"] = target.connection.engine
        yield target, probe, report
    except Exception as error:
        # Raw driver exceptions can contain SQL text, credentials or host details.
        code = getattr(error, "sqlstate", None)
        if not code and error.args and isinstance(error.args[0], int):
            code = str(error.args[0])
        if code in {"1044", "1045", "1142"}:
            match = re.search(r"@'([0-9a-fA-F.:]+)'", str(error))
            if match:
                with suppress(ValueError):
                    probe.checks["server_seen_client"] = str(
                        ipaddress.ip_address(match[1])
                    )
        reason = _HINTS.get(code, probe.stage + "_failed")
        if probe.stage == "interactive_input":
            reason = "interactive_terminal_and_matching_passwords_required"
        if probe.stage == "excel_export" and isinstance(error, ValueError):
            reason = "check_new_xlsx_path_and_cell_size"
        if probe.stage == "configuration":
            reason = "check_local_service_or_alias_and_vault"
        if probe.stage == "validate_sql":
            reason = "expected_single_read_only_select_within_limit"
        typer.echo(
            json.dumps(
                {
                    **report,
                    "status": "error",
                    "stage": probe.stage,
                    "reason": reason,
                    "code": code,
                },
                ensure_ascii=False,
            )
        )
        raise typer.Exit(1) from None
    typer.echo(json.dumps({**report, "status": "ok"}, ensure_ascii=False))


def _test(
    name: str, table: Tables = None, private_dir: Directory = DEFAULT_PRIVATE_DIR
):
    """Test database login, database selection and optional table access."""
    with _operation(name, private_dir) as (target, probe, _):
        probe.test(target.connection, table or [])


def _diagnose(
    name: str, table: Tables = None, private_dir: Directory = DEFAULT_PRIVATE_DIR
):
    """Check DNS, direct TCP path, server-observed source, login and grants."""
    with _operation(name, private_dir) as (target, probe, _):
        endpoint = target.connection
        probe.stage = "dns"
        addresses = socket.getaddrinfo(
            endpoint.host, endpoint.port, type=socket.SOCK_STREAM
        )
        probe.checks["dns"] = sorted({entry[4][0] for entry in addresses})
        probe.stage = "tcp"
        with socket.create_connection(
            (endpoint.host, endpoint.port), timeout=6
        ) as sock:
            probe.checks.update(
                local_ip=sock.getsockname()[0], peer_ip=sock.getpeername()[0]
            )
        if sys.platform == "darwin":
            with suppress(OSError, subprocess.SubprocessError):
                route = subprocess.check_output(
                    ["/sbin/route", "-n", "get", probe.checks["peer_ip"]],
                    text=True,
                    timeout=3,
                    stderr=subprocess.DEVNULL,
                )
                interface = re.search(r"interface: (\S+)", route)
                if interface:
                    probe.checks["interface"] = interface[1]
                proxy_settings = subprocess.check_output(
                    ["/usr/sbin/scutil", "--proxy"],
                    text=True,
                    timeout=3,
                    stderr=subprocess.DEVNULL,
                )
                probe.checks["system_proxies"] = re.findall(
                    r"(HTTPS?|SOCKS)Enable : 1", proxy_settings
                )
        probe.checks["proxy_env_present"] = any(
            os.getenv(key)
            for key in (
                "HTTPS_PROXY",
                "ALL_PROXY",
                "HTTP_PROXY",
                "http_proxy",
                "https_proxy",
                "all_proxy",
            )
        )
        probe.test(endpoint, table or [])


def _update(
    name: str,
    credentials: Annotated[bool, typer.Option("--credentials")] = False,
    table: Tables = None,
    private_dir: Directory = DEFAULT_PRIVATE_DIR,
):
    """Verify new local credentials interactively before saving a backed-up change."""
    if not credentials:
        raise typer.BadParameter("Specify --credentials to update local login details.")
    with _operation(name, private_dir) as (target, probe, report):
        probe.stage = "interactive_input"
        candidate = target.prompt()
        probe.test(candidate, table or [])
        probe.stage = "backup_and_save"
        target.save(candidate)
        report["saved"] = True


def _tables(name: str, private_dir: Directory = DEFAULT_PRIVATE_DIR):
    """List visible tables and views in the selected database."""
    with _operation(name, private_dir) as (target, probe, report):
        endpoint = target.connection
        with probe.session(endpoint) as connection, connection.cursor() as cursor:
            probe.stage = "tables"
            cursor.execute(
                "SHOW TABLES"
                if endpoint.engine == "mysql"
                else "SELECT table_schema, table_name FROM information_schema.tables "
                "WHERE table_schema NOT IN ('pg_catalog','information_schema') ORDER BY 1,2"
            )
            report["tables"] = [".".join(row) for row in cursor.fetchall()]
            report["count"] = len(report["tables"])


@dataclass(frozen=True, kw_only=True)
class _QueryOptions:
    """Execute a bounded SELECT. Return JSON or a fresh Excel workbook."""

    name: str
    sql: Annotated[
        str | None, typer.Argument(help="Single SELECT. Prefer --file for private SQL.")
    ] = None
    file: Annotated[Path | None, typer.Option("--file")] = None
    excel: Annotated[
        bool, typer.Option("--excel", help="Write a new workbook in Downloads.")
    ] = False
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="New .xlsx path (implies --excel)."),
    ] = None
    limit: Annotated[int, typer.Option("--limit", min=1, max=100000)] = 1000
    private_dir: Directory = DEFAULT_PRIVATE_DIR


# Typer derives the CLI signature and help from the option record.
@wraps(_QueryOptions)
def _query(**options):
    request = _QueryOptions(**options)
    sql, file, output = request.sql, request.file, request.output
    if (sql is None) == (file is None):
        raise typer.BadParameter("Provide either SQL or --file.")
    with _operation(request.name, request.private_dir) as (target, probe, report):
        endpoint = target.connection
        probe.stage = "read_file"
        statement = file.read_text(encoding="utf-8-sig") if file else sql
        probe.stage = "validate_sql"
        validate_query(statement, endpoint.engine, request.limit)
        with probe.session(endpoint) as connection:
            probe.stage = "query"
            columns, rows, truncated = read_rows(connection, statement, request.limit)
        report.update(count=len(rows), truncated=truncated, limit=request.limit)
        if request.excel or output:
            probe.stage = "excel_export"
            if output is None:
                downloads = Path.home() / "Downloads"
                downloads.mkdir(mode=0o700, exist_ok=True)
                output = downloads / datetime.now().strftime(
                    "query-%Y%m%d-%H%M%S-%f.xlsx"
                )
            export_excel(output.expanduser(), columns, rows)
            report["path"] = str(output.expanduser().absolute())
        else:
            report.update(columns=columns, rows=rows)


def register_database_tools(service_app: typer.Typer, db_app: typer.Typer) -> None:
    """Attach database operations to the existing CLI groups."""
    service_app.command("test")(_test)
    service_app.command("diagnose")(_diagnose)
    service_app.command("update")(_update)
    db_app.command("tables")(_tables)
    db_app.command("query")(_query)
