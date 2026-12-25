"""Bounded SELECT execution and safe Excel output for trusted operators."""

from __future__ import annotations

import json
import os
import re
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import pymysql

from zata_ops.db._service_connections import (
    DatabaseServiceConnection,
    connect_postgres_service,
)


@dataclass
class Probe:
    """Accumulate non-secret diagnostic stages even if a later step fails."""

    stage: str = "configuration"
    checks: dict = field(default_factory=dict)

    @contextmanager
    def session(self, endpoint: DatabaseServiceConnection):
        """Connect without a default MySQL database to isolate access errors."""
        self.stage = "login"
        mysql = endpoint.engine == "mysql"
        if mysql:
            connection = pymysql.connect(
                host=endpoint.host,
                port=endpoint.port,
                user=endpoint.username,
                password=endpoint.password,
                connect_timeout=8,
                read_timeout=30,
                write_timeout=10,
                local_infile=False,
            )
        else:
            self.stage = "connect_database"
            connection = connect_postgres_service(
                endpoint, endpoint.database, autocommit=True
            )
        try:
            self.checks["login"] = True
            if mysql:
                self.stage = "select_database"
                connection.select_db(endpoint.database)
            self.stage = "read_only"
            with connection.cursor() as cursor:
                if mysql:
                    cursor.execute("START TRANSACTION READ ONLY")
                else:
                    cursor.execute("BEGIN READ ONLY")
                    cursor.execute("SET LOCAL statement_timeout = '30s'")
            self.checks["read_only"] = True
            yield connection
        finally:
            connection.close()

    def test(self, endpoint: DatabaseServiceConnection, tables: list[str]) -> None:
        """Verify login, target database and any explicitly requested tables."""
        mysql = endpoint.engine == "mysql"
        with self.session(endpoint) as connection, connection.cursor() as cursor:
            self.stage = "test"
            cursor.execute("SELECT 1")
            if cursor.fetchone()[0] != 1:
                raise ValueError("unexpected probe result")
            self.checks["select"] = True
            if mysql:
                cursor.execute("SELECT SUBSTRING_INDEX(USER(), '@', -1)")
            else:
                cursor.execute("SELECT inet_client_addr()::text")
            self.checks["server_seen_client"] = cursor.fetchone()[0]
            self.stage = "table_access"
            readable = []
            self.checks["readable_tables"] = readable
            for name in tables:
                if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", name):
                    raise ValueError("invalid table")
                quote_char = "`" if mysql else '"'
                self.checks["checking_table"] = name
                cursor.execute(f"SELECT 1 FROM {quote_char}{name}{quote_char} LIMIT 1")
                cursor.fetchone()
                readable.append(name)
                del self.checks["checking_table"]


def validate_query(statement: str, engine: str, limit: int) -> None:
    """Require one SELECT and reject embedded writes, export and locking clauses."""
    import sqlglot
    from sqlglot import exp

    if "/*!" in statement or "/*M!" in statement.upper():
        raise ValueError("executable comment")
    dialect = "mysql" if engine == "mysql" else "postgres"
    parsed = sqlglot.parse(statement, read=dialect)
    if len(parsed) != 1 or not isinstance(parsed[0], (exp.Select, exp.SetOperation)):
        raise ValueError("single select required")
    if parsed[0].find(
        exp.DML, exp.DDL, exp.Into, exp.Lock, exp.Command, exp.Transaction, exp.Copy
    ):
        raise ValueError("unsafe statement")
    # MySQL ignores SQL_SELECT_LIMIT when the query supplies its own LIMIT.
    bound = parsed[0].args.get("limit")
    if engine == "mysql" and bound is not None:
        count = bound.expression
        if (
            not isinstance(count, exp.Literal)
            or not count.is_int
            or int(count.this) > limit
        ):
            raise ValueError("explicit limit exceeds requested maximum")


def _cell(value):
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, Decimal) or (isinstance(value, int) and abs(value) >= 10**15):
        return str(value)
    if isinstance(value, (list, tuple, dict)):
        return json.dumps(value, ensure_ascii=False, default=str)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def read_rows(
    connection, statement: str, limit: int
) -> tuple[list[str], list[list], bool]:
    """Fetch one extra row with a session limit or a PostgreSQL server cursor."""
    mysql = isinstance(connection, pymysql.Connection)
    with (
        connection.cursor() if mysql else connection.cursor(name="zata_ops_query")
    ) as cursor:
        if mysql:
            cursor.execute("SET SESSION SQL_SELECT_LIMIT = %s", (limit + 1,))
        cursor.execute(statement)
        records = cursor.fetchmany(limit + 1)
        columns = [column[0] for column in cursor.description]
        return (
            columns,
            [[_cell(value) for value in row] for row in records[:limit]],
            len(records) > limit,
        )


def export_excel(destination: Path, columns: list[str], rows: list[list]) -> None:
    """Publish a complete private XLSX without replacing an existing path."""
    import xlsxwriter

    if destination.suffix.lower() != ".xlsx" or destination.exists():
        raise ValueError("expected new xlsx path")
    options = {
        "strings_to_formulas": False,
        "strings_to_urls": False,
        "constant_memory": True,
    }
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        path = Path(staging) / "report.xlsx"
        with xlsxwriter.Workbook(path, {**options, "tmpdir": staging}) as book:
            sheet = book.add_worksheet("Query")
            header = book.add_format(
                {"bold": True, "font_color": "#FFFFFF", "bg_color": "#125163"}
            )
            sheet.freeze_panes(1, 0)
            sheet.set_row(0, 24)
            widths = [max(14, len(label) * 2) for label in columns]
            for index, record in enumerate([columns, *rows]):
                for col, value in enumerate(record):
                    style = header if index == 0 else None
                    if isinstance(value, str):
                        result = sheet.write_string(index, col, value, style)
                    else:
                        result = sheet.write(index, col, value, style)
                    if result != 0:
                        raise ValueError("cell exceeds Excel limits")
                    widths[col] = min(60, max(widths[col], len(str(value)) + 3))
            for col, width in enumerate(widths):
                sheet.set_column(col, col, width)
            sheet.autofilter(0, 0, len(rows), len(columns) - 1)
        path.chmod(0o600)
        os.link(path, destination)
