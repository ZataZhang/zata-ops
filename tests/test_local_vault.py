"""Exercise the native vault encryption and key package with synthetic identities."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from zata_ops.vault.access import audited_credential
from zata_ops.vault.revisions import RevisionWrite, apply_change
from zata_ops.vault.store import (
    export_snapshot,
    initialize_database,
    open_database,
    verify_database,
)
from zata_ops.vault.unlock import VaultError, create_key_package, unwrap_key


@pytest.mark.skipif(
    not shutil.which("age") or not shutil.which("age-keygen"),
    reason="requires the real age executable",
)
def test_two_identities_open_encrypted_snapshot(tmp_path, monkeypatch):
    """Each matching identity can open the same snapshot independently."""
    pytest.importorskip("sqlcipher3")
    identities = [tmp_path / name for name in ("local", "recovery", "unrelated")]
    recipients = []
    for identity_path in identities:
        subprocess.run(
            ["age-keygen", "-o", str(identity_path)], check=True, capture_output=True
        )
        recipients.append(
            subprocess.check_output(["age-keygen", "-y", str(identity_path)], text=True)
        )

    recipient_path = tmp_path / "recipients"
    recipient_path.write_text("".join(recipients[:2]), encoding="utf-8")
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(recipient_path))
    package_path = tmp_path / "vault.key.age"
    database_key = create_key_package(package_path)
    source_path = tmp_path / "source.db"
    snapshot_path = tmp_path / "snapshot.db"
    with open_database(source_path, database_key, create=True) as database:
        initialize_database(database, "synthetic-vault")
        export_snapshot(database, snapshot_path, database_key)

    for identity_path in identities[:2]:
        monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identity_path))
        with open_database(snapshot_path, unwrap_key(package_path)) as recovered:
            verify_database(recovered, "synthetic-vault")
            assert recovered.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identities[2]))
    with pytest.raises(VaultError, match="vault_identity_unlock_failed"):
        unwrap_key(package_path)

    with sqlite3.connect(snapshot_path) as ordinary_database:
        with pytest.raises(sqlite3.DatabaseError):
            ordinary_database.execute("SELECT name FROM sqlite_master").fetchall()


def test_transaction_rolls_back_on_later_conflict(tmp_path):
    """A conflict cannot leave a service or a credential half-written."""
    pytest.importorskip("sqlcipher3")
    with open_database(
        tmp_path / "vault.db", bytes(range(32)), create=True
    ) as database:
        initialize_database(database, "synthetic-vault")
        service = RevisionWrite("service", "example", None, {"username": "operator"})
        assert apply_change(database, [service], source="test", action="create")
        revision_id = database.execute(
            "SELECT current_revision_id FROM config_entries"
        ).fetchone()[0]
        same_service = RevisionWrite("service", "example", revision_id, service.payload)
        assert (
            apply_change(database, [same_service], source="test", action="update")
            is None
        )

        credential = RevisionWrite("credential", "EXAMPLE_KEY", None, "synthetic-key")
        with pytest.raises(VaultError, match="vault_version_conflict"):
            apply_change(
                database, [credential, service], source="test", action="update"
            )
        assert database.execute("SELECT kind, name FROM config_entries").fetchall() == [
            ("service", "example")
        ]
        assert database.execute("SELECT count(*) FROM config_changes").fetchone() == (
            1,
        )


@pytest.mark.skipif(
    not shutil.which("age") or not shutil.which("age-keygen"),
    reason="requires the real age executable",
)
def test_installed_cli_reads_credential_metadata_and_audit(tmp_path, monkeypatch):
    """CLI output contains metadata and audit events without credential values."""
    pytest.importorskip("sqlcipher3")
    identity_path = tmp_path / "identity"
    subprocess.run(
        ["age-keygen", "-o", str(identity_path)], check=True, capture_output=True
    )
    recipient_path = tmp_path / "recipients"
    recipient_path.write_bytes(
        subprocess.check_output(["age-keygen", "-y", str(identity_path)])
    )
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(recipient_path))
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identity_path))
    private_dir = tmp_path / "private"
    private_dir.mkdir(mode=0o700)
    key = create_key_package(private_dir / "vault.key.age")
    with open_database(private_dir / "vault.db", key, create=True) as database:
        initialize_database(database, "fixture-vault")
        writes = [
            RevisionWrite("credential", "EXAMPLE_KEY", None, "fixture-secret-value"),
            RevisionWrite("service", "example", None, {"password_env": "EXAMPLE_KEY"}),
        ]
        apply_change(database, writes, source="test", action="create")
        credential_revision = database.execute(
            "SELECT current_revision_id FROM config_entries WHERE kind = 'credential'"
        ).fetchone()[0]
        apply_change(
            database,
            [
                RevisionWrite(
                    "credential",
                    "EXAMPLE_KEY",
                    credential_revision,
                    "fixture-secret-value-v2",
                )
            ],
            source="test",
            action="update",
        )
        with audited_credential(database, "EXAMPLE_KEY", action="clipboard_copy"):
            assert database.execute(
                "SELECT outcome FROM credential_access_events"
            ).fetchall() == [("pending",)]
    (private_dir / "store.json").write_text(
        json.dumps({"store": "vault", "schema_version": 1, "uuid": "fixture-vault"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ZATA_OPS_PRIVATE_DIR", str(private_dir))
    for command, expected_field in [
        (["secret", "list"], "services"),
        (["vault", "history", "--kind", "credential"], "revisions"),
        (
            ["vault", "diff", "credential", "EXAMPLE_KEY", "--from", "1", "--to", "2"],
            "changed",
        ),
        (["vault", "access-log", "--name", "EXAMPLE_KEY"], "events"),
    ]:
        result = subprocess.run(
            [sys.executable, "-m", "zata_ops", *command],
            check=True,
            capture_output=True,
            text=True,
        )
        assert "EXAMPLE_KEY" in result.stdout
        assert expected_field in result.stdout
        assert "fixture-secret-value" not in result.stdout
        if expected_field == "events":
            assert [
                event["outcome"] for event in json.loads(result.stdout)["events"]
            ] == ["pending", "succeeded"]

    non_interactive = subprocess.run(
        [sys.executable, "-m", "zata_ops", "secret", "copy", "EXAMPLE_KEY"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    assert non_interactive.returncode
    assert "vault_copy_requires_interactive_terminal" in non_interactive.stderr
    assert "fixture-secret-value" not in non_interactive.stderr

    from zata_ops.vault.active import open_active_vault

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("private/\n", encoding="utf-8")
    credentials_cli = (
        Path(__file__).resolve().parents[1] / "scripts/diagnostics/private_secrets.py"
    )
    launch_marker = tmp_path / "child-started"
    command = [
        sys.executable,
        str(credentials_cli),
        "--private-dir",
        str(private_dir),
        "run",
        "--env",
        "EXAMPLE_KEY",
        "--",
        sys.executable,
        "-c",
        "from pathlib import Path; import os,sys; assert os.environ['EXAMPLE_KEY']; Path(sys.argv[1]).touch()",
        str(launch_marker),
    ]
    subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    assert launch_marker.exists()
    launch_marker.unlink()
    with open_active_vault(private_dir) as opened:
        opened.execute(
            "CREATE TRIGGER refuse_audit BEFORE INSERT ON credential_access_events "
            "BEGIN SELECT RAISE(ABORT, 'test-only audit failure'); END"
        )
        opened.commit()
    failed_delivery = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True
    )
    assert failed_delivery.returncode
    assert not launch_marker.exists()

    with open_active_vault(private_dir) as opened:
        opened.execute("DROP TRIGGER refuse_audit")
        opened.execute(
            "CREATE TRIGGER refuse_result BEFORE INSERT ON credential_access_events "
            "WHEN NEW.outcome != 'pending' "
            "BEGIN SELECT RAISE(ABORT, 'test-only result audit failure'); END"
        )
        opened.commit()
    command[-2] = (
        "from pathlib import Path; import os,sys; assert os.environ['EXAMPLE_KEY']\n"
        "with Path(sys.argv[1]).open('a', encoding='utf-8') as marker: marker.write('launch')"
    )
    failed_result = subprocess.run(
        command, cwd=tmp_path, capture_output=True, text=True
    )
    assert failed_result.returncode
    assert "Command finished; exit=0;" in failed_result.stdout
    assert "do not retry automatically" in failed_result.stderr
    assert launch_marker.read_text(encoding="utf-8") == "launch"

    from zata_ops.private_credentials import credential_write_state, store_secret

    secret_path = private_dir / "secrets.env"
    expected = credential_write_state(secret_path, "EXAMPLE_KEY")
    with open_active_vault(private_dir) as opened:
        assert apply_change(
            opened,
            [
                RevisionWrite(
                    "credential",
                    "EXAMPLE_KEY",
                    expected.revision,
                    "concurrent-fixture-value",
                )
            ],
            source="test",
            action="update",
        )
    with pytest.raises(ValueError, match="credential changed during input"):
        store_secret(
            secret_path, "EXAMPLE_KEY", "stale-fixture-value", expected=expected
        )
    with open_active_vault(private_dir) as opened:
        from zata_ops.vault.revisions import current_revision

        current = current_revision(opened, "credential", "EXAMPLE_KEY")
        assert current.payload == "concurrent-fixture-value"

    missing_identity = tmp_path / "synthetic-missing-identity.age"
    with monkeypatch.context() as wrong_identity:
        wrong_identity.setenv("ZATA_BACKUP_IDENTITY", str(missing_identity))
        unlock_failure = subprocess.run(
            [sys.executable, "-m", "zata_ops", "secret", "list"],
            capture_output=True,
            text=True,
        )
    assert unlock_failure.returncode
    assert "vault_identity_unlock_failed" in unlock_failure.stderr
    assert str(missing_identity) not in unlock_failure.stderr

    (private_dir / "vault.key.age").unlink()
    (private_dir / "secrets.env").write_text(
        "LEGACY_KEY=legacy-value\n", encoding="utf-8"
    )
    failed = subprocess.run(
        [sys.executable, "-m", "zata_ops", "secret", "list"],
        capture_output=True,
        text=True,
    )
    assert failed.returncode
    assert "LEGACY_KEY" not in failed.stdout


@pytest.mark.skipif(
    not shutil.which("age") or not shutil.which("age-keygen"),
    reason="requires the real age executable",
)
def test_migrate_backup_and_recover_with_either_identity(tmp_path, monkeypatch):
    """Migrate via the CLI and recover the same snapshot using either identity."""
    pytest.importorskip("sqlcipher3")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("config/private*/\n", encoding="utf-8")
    private_dir = tmp_path / "config" / "private"
    private_dir.mkdir(parents=True)
    (private_dir / "secrets.env").write_text(
        "EXAMPLE_KEY=fixture-value\n", encoding="utf-8"
    )
    attachments = private_dir / "attachments"
    attachments.mkdir()
    (attachments / "keep.txt").write_text("archive version", encoding="utf-8")
    (attachments / "add.txt").write_text("import me", encoding="utf-8")
    recipients = tmp_path / "recipients"
    identities = [tmp_path / name for name in ("local", "recovery")]
    public_keys = []
    for identity in identities:
        subprocess.run(
            ["age-keygen", "-o", str(identity)], check=True, capture_output=True
        )
        public_keys.append(subprocess.check_output(["age-keygen", "-y", str(identity)]))
    recipients.write_bytes(b"".join(public_keys))
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(recipients))
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identities[0]))
    monkeypatch.setenv("ZATA_OPS_PRIVATE_DIR", str(private_dir))

    def cli(*arguments):
        result = subprocess.run(
            [sys.executable, "-m", "zata_ops", *arguments],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        )
        return json.loads(result.stdout)

    assert cli("vault", "migrate")["status"] == "preview"
    assert cli("vault", "migrate", "--apply")["status"] == "migrated"
    assert not (private_dir / "secrets.env").exists()
    assert cli("secret", "list")[0]["version"] == 1
    assert cli("doctor")["checks"]["services.toml"] == "ok"
    from zata_ops.private_config_archive import restore_backup

    backup_cli = (
        Path(__file__).resolve().parents[1]
        / "scripts/diagnostics/private_config_backup.py"
    )
    archive_output = subprocess.check_output(
        [sys.executable, str(backup_cli), "backup", "--private-dir", str(private_dir)],
        cwd=tmp_path,
        text=True,
    )
    assert "历史截止序号：1" in archive_output
    archive = Path(archive_output.split("本机备份已保存：", 1)[1].split("（", 1)[0])
    assert archive.is_file()
    tracked_dir = tmp_path / "public"
    tracked_dir.mkdir()
    tracked_file = tracked_dir / "example.txt"
    tracked_file.write_text("original", encoding="utf-8")
    subprocess.run(["git", "add", str(tracked_file)], cwd=tmp_path, check=True)
    with pytest.raises(ValueError, match="ignored and untracked"):
        restore_backup(archive, tracked_dir, apply_restore=True)
    assert list(tracked_dir.iterdir()) == [tracked_file]
    assert tracked_file.read_text(encoding="utf-8") == "original"

    unsupported_destination = private_dir.with_name("private-unsupported")
    with monkeypatch.context() as platform_context:
        platform_context.setattr(sys, "platform", "win32")
        with pytest.raises(VaultError, match="vault_platform_unsupported"):
            restore_backup(archive, unsupported_destination, apply_restore=True)
    assert not unsupported_destination.exists()
    delete_command = (
        "vault",
        "delete",
        "credential",
        "EXAMPLE_KEY",
        "--expected-version",
        "1",
    )
    old_guard = cli(*delete_command)["write_guard"]
    assert restore_backup(archive, private_dir, apply_restore=True).applied
    rejected = subprocess.run(
        [
            sys.executable,
            "-m",
            "zata_ops",
            *delete_command,
            "--apply",
            "--write-guard",
            old_guard,
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert rejected.returncode and "vault_version_conflict" in rejected.stderr
    assert cli(*delete_command)["write_guard"] != old_guard

    damaged = tmp_path / "damaged.tar.gz.age"
    damaged.write_bytes(archive.read_bytes()[:-10])
    with pytest.raises(ValueError):
        restore_backup(damaged, private_dir, apply_restore=True)
    assert cli("secret", "list")[0]["version"] == 1

    from zata_ops.private_config_backup import _create_archive, open_backup_archive

    newer_schema_dir = tmp_path / "synthetic-newer-schema"
    newer_schema_dir.mkdir()
    with open_backup_archive(archive) as readable:
        for name in ("vault.db", "vault.key.age", "store.json", "vault.manifest.json"):
            source = readable.extractfile(name)
            assert source is not None
            with source:
                (newer_schema_dir / name).write_bytes(source.read())
    manifest_path = newer_schema_dir / "vault.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["schema_version"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    newer_archive = _create_archive(newer_schema_dir)
    with pytest.raises(VaultError, match="vault_snapshot_manifest_invalid"):
        restore_backup(newer_archive, private_dir, apply_restore=True)
    assert cli("secret", "list")[0]["version"] == 1

    server_file = tmp_path / "server.json"
    server_file.write_text(
        json.dumps(
            {
                "public_ip": "192.0.2.10",
                "private_ip": "",
                "cpu_cores": 2,
                "memory_gb": 4,
                "region": "synthetic",
                "notes": "",
                "applications_inventory_status": "pending",
                "ssh": {
                    "user": "",
                    "port": "",
                    "identity_file": "",
                    "verification_status": "pending",
                },
                "applications": [],
            }
        ),
        encoding="utf-8",
    )
    create_server = (
        "vault",
        "create",
        "server",
        "synthetic-server",
        "--input-file",
        str(server_file),
    )
    assert cli(
        *create_server, "--apply", "--write-guard", cli(*create_server)["write_guard"]
    )["changed"]
    assert cli("doctor")["checks"]["servers.toml"] == "ok"
    from zata_ops.inventory import load_inventory

    inventory = load_inventory(private_dir / "servers.toml")
    assert str(inventory.servers[0].public_ip) == "192.0.2.10"

    write_file = tmp_path / "object.json"
    write_file.write_text(
        json.dumps(
            {
                "server": "",
                "type": "other",
                "host": "example.invalid",
                "port": "",
                "database": "",
                "username": "initial-user",
                "notes": "",
                "password_env": "EXAMPLE_KEY",
            }
        ),
        encoding="utf-8",
    )
    create = ("vault", "create", "service", "example", "--input-file", str(write_file))
    created = cli(*create, "--apply", "--write-guard", cli(*create)["write_guard"])
    assert created["changed"]

    patch = tmp_path / "patch.json"
    patch.write_text('{"username":"updated-user"}', encoding="utf-8")
    update = (
        "vault",
        "update",
        "service",
        "example",
        "--patch-file",
        str(patch),
        "--expected-version",
        "1",
    )
    update_guard = cli(*update)["write_guard"]
    guarded_write = [
        sys.executable,
        "-m",
        "zata_ops",
        *update,
        "--apply",
        "--write-guard",
        update_guard,
    ]
    with subprocess.Popen(
        guarded_write,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as first, subprocess.Popen(
        guarded_write,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as second:
        outcomes = [
            (process, *process.communicate(timeout=30)) for process in (first, second)
        ]
    assert sorted(process.returncode for process, _, _ in outcomes) == [0, 2]
    assert any("vault_version_conflict" in stderr for _, _, stderr in outcomes)
    assert any(stdout and json.loads(stdout)["changed"] for _, stdout, _ in outcomes)
    assert cli("vault", "diff", "service", "example", "--from", "1", "--to", "2")[
        "fields"
    ]["username"] == {"before": "initial-user", "after": "updated-user"}
    rollback = (
        "vault",
        "rollback",
        "service",
        "example",
        "--to",
        "1",
        "--field",
        "username",
        "--expected-version",
        "2",
    )
    rollback_preview = cli(*rollback)
    assert rollback_preview["fields"] == ["username"]
    assert rollback_preview["dependencies"] == [
        {"kind": "credential", "name": "EXAMPLE_KEY"}
    ]
    assert rollback_preview["affected_objects"] == [
        {"kind": "service", "name": "example"}
    ]
    assert cli(*rollback, "--apply", "--write-guard", rollback_preview["write_guard"])[
        "changed"
    ]
    deletion = subprocess.run(
        [sys.executable, "-m", "zata_ops", *delete_command],
        cwd=tmp_path,
        capture_output=True,
        text=True,
    )
    assert deletion.returncode == 2
    assert "vault_object_is_referenced" in deletion.stderr
    assert json.loads(deletion.stdout)["references"] == [
        {"kind": "service", "name": "example"}
    ]
    assert cli("secret", "list")[0]["version"] == 1
    assert (
        cli("service", "show", "example")["services"][0]["username"] == "initial-user"
    )

    write_file.write_text(
        '{"repo":"example/demo","workflow":"ci.yml","environment":"test"}',
        encoding="utf-8",
    )
    target = (
        "vault",
        "create",
        "deploy_target",
        "demo",
        "--input-file",
        str(write_file),
    )
    assert cli(*target, "--apply", "--write-guard", cli(*target)["write_guard"])[
        "changed"
    ]
    remove = ("vault", "delete", "deploy_target", "demo", "--expected-version", "1")
    remove_preview = cli(*remove)
    assert remove_preview["creates_tombstone"] is True
    assert cli(*remove, "--apply", "--write-guard", remove_preview["write_guard"])[
        "changed"
    ]
    recreate_preview = cli(*target)
    assert recreate_preview["previous_state"] == "tombstone"
    assert cli(*target, "--apply", "--write-guard", recreate_preview["write_guard"])[
        "changed"
    ]
    assert [
        row["version"]
        for row in cli("vault", "history", "--kind", "deploy_target")["revisions"]
    ] == [1, 2, 3]

    assert cli("vault", "migrate", "--apply")["status"] == "already_migrated"
    original_marker = (private_dir / "store.json").read_bytes()
    (attachments / "keep.txt").write_text("local version", encoding="utf-8")
    (attachments / "add.txt").unlink()
    merge = restore_backup(
        archive, private_dir, merge_existing=True, apply_restore=True
    )
    assert merge.added_member_paths == ("attachments/add.txt",)
    assert {"vault.db", "vault.key.age", "store.json"}.issubset(
        merge.skipped_member_paths
    )
    assert (attachments / "keep.txt").read_text(encoding="utf-8") == "local version"
    assert (attachments / "add.txt").read_text(encoding="utf-8") == "import me"
    assert (private_dir / "store.json").read_bytes() == original_marker
    assert (
        cli("service", "show", "example")["services"][0]["username"] == "initial-user"
    )

    for number, identity in enumerate(identities):
        restored_dir = private_dir.with_name(f"private-restored-{number}")
        monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identity))
        restore_command = [
            sys.executable,
            str(backup_cli),
            "restore",
            str(archive),
            "--private-dir",
            str(restored_dir),
        ]
        preview = subprocess.check_output(restore_command, cwd=tmp_path, text=True)
        assert "历史截止序号：1" in preview
        assert not restored_dir.exists()
        applied = subprocess.check_output(
            [*restore_command, "--apply"], cwd=tmp_path, text=True
        )
        assert "私有配置已恢复" in applied
        monkeypatch.setenv("ZATA_OPS_PRIVATE_DIR", str(restored_dir))
        assert cli("secret", "list")[0]["version"] == 1
        assert cli("vault", "history")["revisions"][0]["action"] == "baseline"


def test_uncommitted_restore_is_recovered_by_new_process(tmp_path):
    """A crash after replacing an attachment restores the original contents."""
    destination = tmp_path / "private"
    destination.mkdir()
    (destination / "attachment.txt").write_text("old", encoding="utf-8")
    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / "attachment.txt").write_text("new", encoding="utf-8")
    script = """
import os
import sys
from pathlib import Path
from zata_ops.vault.restore import _switch_files
destination, staging = map(Path, sys.argv[1:])
original_replace = Path.replace
def replace_then_crash(source, target):
    result = original_replace(source, target)
    if Path(target) == destination / "attachment.txt":
        os._exit(77)
    return result
Path.replace = replace_then_crash
_switch_files(destination, staging, {"attachment.txt"}, {"attachment.txt"})
"""
    crashed = subprocess.run(
        [sys.executable, "-c", script, str(destination), str(staging)], check=False
    )
    assert crashed.returncode == 77
    assert (destination / "attachment.txt").read_text(encoding="utf-8") == "new"
    environment = dict(os.environ, ZATA_OPS_PRIVATE_DIR=str(destination))
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from pathlib import Path; import os; "
            "from zata_ops.vault.active import private_operation\n"
            "with private_operation(Path(os.environ['ZATA_OPS_PRIVATE_DIR'])): pass",
        ],
        env=environment,
        check=True,
    )
    assert (destination / "attachment.txt").read_text(encoding="utf-8") == "old"
    assert not (destination / ".vault-switch.json").exists()


@pytest.mark.parametrize("interruption", [".vault-switch.json", "secrets.env"])
@pytest.mark.skipif(
    not shutil.which("age") or not shutil.which("age-keygen"),
    reason="requires the real age executable",
)
def test_migration_resumes_without_duplicate_baseline(
    tmp_path, monkeypatch, interruption
):
    """A fresh CLI resumes interrupted publication or just the source cleanup."""
    pytest.importorskip("sqlcipher3")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("private/\n", encoding="utf-8")
    directory = tmp_path / "private"
    directory.mkdir()
    legacy = directory / "secrets.env"
    legacy.write_text("EXAMPLE_KEY=synthetic-migration-value\n", encoding="utf-8")
    identity = tmp_path / "identity"
    recipients = tmp_path / "recipients"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    recipients.write_bytes(subprocess.check_output(["age-keygen", "-y", str(identity)]))
    monkeypatch.setenv("ZATA_BACKUP_RECIPIENT", str(recipients))
    monkeypatch.setenv("ZATA_BACKUP_IDENTITY", str(identity))
    monkeypatch.setenv("ZATA_OPS_PRIVATE_DIR", str(directory))
    if interruption == ".vault-switch.json":
        wrong_identity = tmp_path / "unrelated-identity"
        subprocess.run(
            ["age-keygen", "-o", str(wrong_identity)], check=True, capture_output=True
        )
        wrong_environment = dict(os.environ, ZATA_BACKUP_IDENTITY=str(wrong_identity))
        denied = subprocess.run(
            [sys.executable, "-m", "zata_ops", "vault", "migrate", "--apply"],
            cwd=tmp_path,
            env=wrong_environment,
            capture_output=True,
        )
        assert denied.returncode
        assert legacy.exists()
        assert not (directory / "vault.db").exists()
    interrupt_cli = """
import os
import runpy
import sys
from pathlib import Path
directory, interruption = Path(sys.argv[1]), sys.argv[2]
unlink = Path.unlink
def interrupt(path, *args, **kwargs):
    if path == directory / interruption:
        os._exit(77)
    return unlink(path, *args, **kwargs)
Path.unlink = interrupt
sys.argv = ['zata-ops', 'vault', 'migrate', '--apply']
runpy.run_module('zata_ops', run_name='__main__')
"""
    crashed = subprocess.run(
        [sys.executable, "-c", interrupt_cli, str(directory), interruption],
        cwd=tmp_path,
        capture_output=True,
    )
    assert crashed.returncode == 77
    assert legacy.exists()
    cli = [sys.executable, "-m", "zata_ops"]
    if interruption == ".vault-switch.json":
        assert (directory / interruption).exists()
        preview = subprocess.check_output([*cli, "vault", "migrate"], cwd=tmp_path)
        assert json.loads(preview)["status"] == "preview"
        assert not (directory / "vault.db").exists()
    else:
        status = subprocess.check_output([*cli, "vault", "status"], cwd=tmp_path)
        assert json.loads(status)["cleanup_pending"] is True
    subprocess.run(
        [*cli, "vault", "migrate", "--apply"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    assert not legacy.exists()
    history = subprocess.check_output([*cli, "vault", "history"], cwd=tmp_path)
    assert [revision["action"] for revision in json.loads(history)["revisions"]] == [
        "baseline"
    ]


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="requires flock")
def test_legacy_delivery_holds_migration_lock_until_child_start(tmp_path):
    """Mode selection and delivery share a lock without blocking nested commands."""
    import errno
    import fcntl
    import time

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("private/\n", encoding="utf-8")
    directory = tmp_path / "private"
    directory.mkdir()
    (directory / "secrets.env").write_text(
        "EXAMPLE_KEY=synthetic-value\n", encoding="utf-8"
    )
    ready = tmp_path / "before-child-start"
    release = tmp_path / "allow-child-start"
    diagnostics = (
        Path(__file__).resolve().parents[1] / "scripts/diagnostics/private_secrets.py"
    )
    script = """
import subprocess, sys, runpy, time
from pathlib import Path
diagnostics, directory, ready, release = map(Path, sys.argv[1:])
popen = subprocess.Popen
def pause_before_launch(arguments, *args, **kwargs):
    if "synthetic-legacy-child" in arguments:
        ready.touch()
        deadline = time.monotonic() + 10
        while not release.exists():
            if time.monotonic() >= deadline:
                raise RuntimeError('test did not authorize child start')
            time.sleep(0.02)
    return popen(arguments, *args, **kwargs)
subprocess.Popen = pause_before_launch
sys.path.insert(0, str(diagnostics.parent))
child = "import os,subprocess,sys; assert os.environ['EXAMPLE_KEY']; subprocess.run([sys.executable, '-m', 'zata_ops', 'secret', 'list', '--private-dir', sys.argv[1]], check=True)"
sys.argv = [str(diagnostics), '--private-dir', str(directory), 'run', '--env', 'EXAMPLE_KEY', '--', sys.executable, '-c', child, str(directory), 'synthetic-legacy-child']
runpy.run_path(str(diagnostics), run_name='__main__')
"""
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            script,
            str(diagnostics),
            str(directory),
            str(ready),
            str(release),
        ],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as delivery:
        try:
            deadline = time.monotonic() + 10
            while (
                not ready.exists()
                and delivery.poll() is None
                and time.monotonic() < deadline
            ):
                time.sleep(0.02)
            assert ready.exists()
            with (directory / ".vault.lock").open("rb") as lock:
                with pytest.raises(BlockingIOError) as blocked:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                assert blocked.value.errno in {errno.EACCES, errno.EAGAIN}
        finally:
            release.touch()
        try:
            stdout, stderr = delivery.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            delivery.kill()
            delivery.communicate()
            raise
        assert delivery.returncode == 0, stderr
        assert b"output suppressed" in stdout
