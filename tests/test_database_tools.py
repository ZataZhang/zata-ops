"""Exercise local database commands without real operator credentials."""

import json
from dataclasses import replace
from unittest.mock import MagicMock
from zipfile import ZipFile

import pymysql
import pytest
from test_private_secrets import credential_dir as private_fixture
from typer.testing import CliRunner

from zata_ops.cli import app
from zata_ops.db._access import LocalDatabase
from zata_ops.db._read import Probe, export_excel, validate_query

runner = CliRunner()


@pytest.fixture
def directory(monkeypatch):
    with_context = private_fixture.__wrapped__()
    path = next(with_context)
    monkeypatch.setenv("ZATA_OPS_PRIVATE_DIR", str(path))
    (path / "database-aliases.toml").write_text(
        '[aliases]\ndemo="DEMO_DSN"\n', encoding="utf-8"
    )
    (path / "secrets.env").write_text(
        "DEMO_DSN='mysql://reader:example%40token@db.invalid/sample'\n",
        encoding="utf-8",
    )
    try:
        yield path
    finally:
        with_context.close()


def test_alias_metadata_and_hidden_login(directory):
    for args in (["service", "list"], ["service", "show", "demo"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 0
        assert json.loads(result.stdout)["services"][0]["name"] == "demo"
        assert "token" not in result.stdout
    target = LocalDatabase.resolve(directory, "demo")
    assert target.connection.password == "example@token"
    assert "token" not in repr(target.connection)


@pytest.mark.parametrize(
    "code,stage", [(1045, "login"), (1044, "select_database"), (1142, "table_access")]
)
def test_diagnosis_separates_authentication_from_grants(
    directory, monkeypatch, code, stage
):
    failed = pymysql.OperationalError(code, "example@token")
    driver = MagicMock()
    connection = driver.return_value
    if code == 1045:
        driver.side_effect = failed
    elif code == 1044:
        connection.select_db.side_effect = failed
    else:
        connection.cursor.return_value.__enter__.return_value.fetchone.side_effect = [
            (1,),
            ("local",),
        ]
        connection.cursor.return_value.__enter__.return_value.execute.side_effect = [
            None,
            None,
            None,
            failed,
        ]
    monkeypatch.setattr(pymysql, "connect", driver)
    result = runner.invoke(app, ["service", "test", "demo", "--table", "example"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["stage"] == stage
    assert "token" not in result.output


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE t SET id=1",
        "SELECT 1; DELETE FROM t",
        "SELECT 1 FOR UPDATE",
        "SELECT 1 INTO OUTFILE 'unknown'",
        "SELECT 1 /*! INTO OUTFILE 'x' */",
        "SELECT 1 LIMIT 10",
    ],
)
def test_reject_before_connect(directory, sql, monkeypatch):
    driver = MagicMock()
    monkeypatch.setattr(pymysql, "connect", driver)
    result = runner.invoke(app, ["db", "query", "demo", sql, "--limit", "2"])
    assert result.exit_code != 0
    assert json.loads(result.stdout)["stage"] == "validate_sql"
    driver.assert_not_called()


def test_read_only_cte():
    validate_query("WITH t AS (SELECT 1) SELECT * FROM t;", "postgresql", 10)
    with pytest.raises(ValueError):
        validate_query(
            "WITH t AS (DELETE FROM logs RETURNING *) SELECT * FROM t", "postgresql", 10
        )


def test_excel_literal_and_no_overwrite(tmp_path):
    destination = tmp_path / "result.xlsx"
    export_excel(
        destination,
        ["code", "formula"],
        [["000123", "=1+2"], ["https://example.invalid", "{=3}"]],
    )
    with ZipFile(destination) as workbook:
        sheet = workbook.read("xl/worksheets/sheet1.xml")
        assert b"000123" in sheet and b"=1+2" in sheet
        assert b"<f>" not in sheet and b"hyperlink" not in sheet
    with pytest.raises(ValueError):
        export_excel(destination, ["x"], [])
    with pytest.raises(ValueError):
        export_excel(tmp_path / "long.xlsx", ["x"], [["a" * 32768]])
    assert not (tmp_path / "long.xlsx").exists()


def test_verified_update_and_stale_write(directory, monkeypatch, backup_test_identity):
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(backup_test_identity) + ".pub")
    original = LocalDatabase.resolve(directory, "demo")
    new = replace(original.connection, username="new@name", password="secret:/#%")
    monkeypatch.setattr(LocalDatabase, "prompt", lambda self: new)
    probe = MagicMock(side_effect=pymysql.OperationalError(1045, new.password))
    monkeypatch.setattr(Probe, "test", probe)
    args = ["service", "update", "demo", "--credentials", "--table", "example"]
    failed = runner.invoke(app, args)
    assert failed.exit_code == 1 and new.password not in failed.output
    assert LocalDatabase.resolve(directory, "demo") == original
    probe.side_effect = None
    saved = runner.invoke(app, args)
    assert saved.exit_code == 0 and new.password not in saved.output
    probe.assert_called_with(new, ["example"])
    assert LocalDatabase.resolve(directory, "demo").connection == new
    assert list((directory / "backups").glob("*.age"))
    with pytest.raises(ValueError):
        original.save(new)


def test_remote_profile_never_falls_back(directory):
    result = runner.invoke(app, ["--profile", "missing", "service", "test", "demo"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["stage"] == "remote_profile_unsupported"


def test_registered_vault_account_change_is_atomic(
    tmp_path, monkeypatch, backup_test_identity
):
    pytest.importorskip("sqlcipher3")
    from zata_ops.services import ServiceConfig
    from zata_ops.vault.store import initialize_database, open_database
    from zata_ops.vault.unlock import create_key_package, recipient_digest
    from zata_ops.vault.validation import register_service_in_vault

    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(backup_test_identity) + ".pub")
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(backup_test_identity))
    key = create_key_package(tmp_path / "vault.key.age")
    with open_database(tmp_path / "vault.db", key, create=True) as database:
        initialize_database(database, "fixture-vault")
    (tmp_path / "store.json").write_text(
        json.dumps(
            {
                "store": "vault",
                "schema_version": 1,
                "uuid": "fixture-vault",
                "recipient_digest": recipient_digest(),
            }
        ),
        encoding="utf-8",
    )
    record = ServiceConfig(
        name="demo",
        server="",
        type="mysql",
        host="db.invalid",
        port=12345,
        database="sample",
        username="reader",
        password_env="DEMO_PASSWORD",
        notes="",
    )
    register_service_in_vault(tmp_path, record, "synthetic-original")
    target = LocalDatabase.resolve(tmp_path, "demo")
    candidate = replace(target.connection, username="next", password="synthetic-new")
    target.save(candidate)
    assert LocalDatabase.resolve(tmp_path, "demo").connection == candidate


def test_file_query_keeps_large_ids_and_truncates(directory, monkeypatch):
    statement = directory / "sample.sql"
    statement.write_text("SELECT id FROM reports", encoding="utf-8")
    connection = MagicMock(spec=pymysql.Connection)
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.description = [("id",)]
    cursor.fetchmany.return_value = [(1234567890123456789,), (2,)]
    monkeypatch.setattr(pymysql, "connect", lambda **kw: connection)
    result = runner.invoke(
        app, ["db", "query", "demo", "--file", str(statement), "--limit", "1"]
    )
    assert result.exit_code == 0
    report = json.loads(result.stdout)
    assert report["truncated"] and report["rows"] == [["1234567890123456789"]]
    assert cursor.execute.call_args_list[0].args == ("START TRANSACTION READ ONLY",)


def _alias(*args):
    return runner.invoke(app, ["service", "alias", *args])


def test_alias_lifecycle(directory, monkeypatch, backup_test_identity):
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(backup_test_identity) + ".pub")
    path = directory / "database-aliases.toml"
    path.unlink()
    secrets = directory / "secrets.env"
    with secrets.open("a", encoding="utf-8") as stream:
        stream.write(
            "NEXT_DSN='postgresql://reader:example%40token@db.invalid/sample'\n"
        )
    before = secrets.read_bytes()
    assert _alias("add", "sample", "DEMO_DSN", "--dry-run").exit_code == 0
    assert not path.exists() and not (directory / "backups").exists()
    added = _alias("add", "sample", "DEMO_DSN")
    assert added.exit_code == 0 and "token" not in added.output
    assert path.stat().st_mode & 0o777 == 0o600
    assert LocalDatabase.resolve(directory, "sample").connection.engine == "mysql"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n# preserve\n[unrelated]\nkeep = true\n")
    assert _alias("rename", "sample", "新库.v2").exit_code == 0
    assert _alias("set", "新库.v2", "NEXT_DSN").exit_code == 0
    assert LocalDatabase.resolve(directory, "新库.v2").connection.engine == "postgresql"
    assert json.loads(_alias("set", "新库.v2", "NEXT_DSN").stdout)["changed"] is False
    assert _alias("remove", "新库.v2").exit_code == 0
    assert json.loads(_alias("list").stdout)["aliases"] == []
    assert secrets.read_bytes() == before
    assert "# preserve" in path.read_text(encoding="utf-8")
    assert "keep = true" in path.read_text(encoding="utf-8")
    assert len(list((directory / "backups").glob("*.age"))) == 4


@pytest.mark.parametrize(
    "args",
    [
        ["add", "demo", "UNKNOWN"],
        ["add", "duplicate", "DEMO_DSN"],
        ["add", "absent", "UNKNOWN"],
        ["add", "broken", "INVALID_DSN"],
        ["set", "unknown", "DEMO_DSN"],
        ["rename", "demo", "taken"],
        ["remove", "unknown"],
    ],
)
def test_alias_refuses_invalid_change(directory, args):
    with (directory / "secrets.env").open("a", encoding="utf-8") as stream:
        stream.write("INVALID_DSN='private-value'\n")
    with (directory / "database-aliases.toml").open("a", encoding="utf-8") as stream:
        stream.write('taken="ANOTHER_DSN"\n')
    before = (directory / "database-aliases.toml").read_bytes()
    result = _alias(*args)
    assert result.exit_code == 1 and "private-value" not in result.output
    assert (directory / "database-aliases.toml").read_bytes() == before
    assert not (directory / "backups").exists()


def test_alias_backup_failure_and_profile_guard(directory, monkeypatch):
    path = directory / "database-aliases.toml"
    before = path.read_bytes()
    monkeypatch.setattr(
        "zata_ops.db._alias_cli.create_backup", MagicMock(side_effect=OSError)
    )
    failed = _alias("remove", "demo")
    assert failed.exit_code == 1 and "backup_failed" in failed.stdout
    remote = runner.invoke(
        app, ["--profile", "missing", "service", "alias", "remove", "demo"]
    )
    assert remote.exit_code == 1 and "remote_profile_unsupported" in remote.stdout
    assert path.read_bytes() == before
