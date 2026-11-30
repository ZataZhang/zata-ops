"""Verify role CLI compensation against the real encrypted local store."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from zata_ops.cli import app
from zata_ops.db import _role_cli
from zata_ops.services import ServiceConfig, load_services
from zata_ops.vault.activation import initialize_vault
from zata_ops.vault.active import open_active_vault
from zata_ops.vault.revisions import current_revision
from zata_ops.vault.validation import register_service_in_vault

CLI = CliRunner()
ADMIN_VALUE = "synthetic-admin-value"
EXISTING_VALUE = "synthetic-existing-role-value"


@pytest.fixture
def role_vault(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a disposable vault with two PostgreSQL records."""
    pytest.importorskip("sqlcipher3")
    if not shutil.which("age") or not shutil.which("age-keygen"):
        pytest.skip("requires actual age")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".gitignore").write_text("private/\n", encoding="utf-8")
    identity = tmp_path / "age-identity"
    recipients = tmp_path / "age-recipients"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipients.write_bytes(subprocess.check_output(["age-keygen", "-y", str(identity)]))
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identity))
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(recipients))
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_VALUE)
    monkeypatch.setenv("APPLICATION_PASSWORD", EXISTING_VALUE)
    directory = tmp_path / "private"
    directory.mkdir()
    initialize_vault(directory)
    for name, reference, password in (
        ("admin", "ADMIN_PASSWORD", ADMIN_VALUE),
        ("application", "APPLICATION_PASSWORD", EXISTING_VALUE),
    ):
        register_service_in_vault(
            directory,
            ServiceConfig(
                name=name,
                server="",
                type="postgresql",
                host="example.invalid",
                port=5432,
                database="synthetic",
                username=name,
                password_env=reference,
                notes="",
            ),
            password,
        )
    return directory


def test_role_create_compensates_if_vault_commit_fails(role_vault, monkeypatch):
    """A rejected local commit removes the just-created remote role."""
    operations = []
    monkeypatch.setattr(
        _role_cli, "_create_postgres_role", lambda **kwargs: operations.append("create")
    )
    monkeypatch.setattr(
        _role_cli, "_drop_postgres_role", lambda **kwargs: operations.append("drop")
    )
    with open_active_vault(role_vault) as database:
        database.execute(
            "CREATE TRIGGER reject_revision BEFORE INSERT ON config_revisions "
            "BEGIN SELECT RAISE(ABORT, 'synthetic local storage failure'); END"
        )
        database.commit()
    result = CLI.invoke(
        app,
        [
            "db",
            "role",
            "create",
            "--private-dir",
            str(role_vault),
            "--admin-service",
            "admin",
            "--role",
            "new_role",
            "--service-name",
            "new-service",
        ],
    )
    assert result.exit_code == 1
    assert operations == ["create", "drop"]
    assert "vault_database_operation_failed" in result.stderr
    assert ADMIN_VALUE not in result.output
    assert len(load_services(role_vault / "services.toml").services) == 2
    with open_active_vault(role_vault) as database:
        assert database.execute("SELECT count(*) FROM config_changes").fetchone() == (
            2,
        )


@pytest.mark.parametrize("previous_accepted", [True, False])
def test_role_rotate_reports_confirmed_compensation_or_unknown_state(
    role_vault,
    monkeypatch,
    previous_accepted,
):
    """The CLI restores the prior value only when PostgreSQL confirms it."""

    def fail_remote_rotation(**kwargs):
        raise RuntimeError("synthetic remote failure")

    monkeypatch.setattr(
        _role_cli, "_alter_postgres_role_password", fail_remote_rotation
    )
    monkeypatch.setattr(
        _role_cli,
        "_role_password_is_accepted",
        lambda connection, **kwargs: previous_accepted
        and kwargs["password"] == EXISTING_VALUE,
    )
    result = CLI.invoke(
        app,
        [
            "db",
            "role",
            "rotate",
            "--private-dir",
            str(role_vault),
            "--admin-service",
            "admin",
            "--service-name",
            "application",
        ],
    )
    assert result.exit_code == 1
    assert EXISTING_VALUE not in result.output
    with open_active_vault(role_vault) as database:
        current = current_revision(database, "credential", "APPLICATION_PASSWORD")
        assert current is not None
        if previous_accepted:
            assert "confirmed and restored locally" in result.stderr
            assert current.payload == EXISTING_VALUE
            assert current.version == 3
        else:
            assert "could not be confirmed" in result.stderr
            assert "remains saved locally" in result.stderr
            assert current.payload != EXISTING_VALUE
            assert current.version == 2
