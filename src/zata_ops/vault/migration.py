"""Import the four supported file-mode sources as a verified baseline."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from dotenv import dotenv_values

from zata_ops.deploy.targets import parse_deploy_targets
from zata_ops.inventory import parse_inventory
from zata_ops.private_config_backup import _create_archive, open_backup_archive
from zata_ops.private_credentials import SECRET_NAME
from zata_ops.services import parse_services_config
from zata_ops.vault.activation import (
    LEGACY_FILES,
    publish_new_vault,
    recover_initialization,
    sync_directory,
)
from zata_ops.vault.active import (
    MARKER_NAME,
    has_vault,
    open_verified_vault,
    operation_lock,
)
from zata_ops.vault.revisions import RevisionWrite
from zata_ops.vault.unlock import VaultError


def migrate_directory(directory: Path, *, apply: bool) -> dict:
    """Preview migration or publish and clean up after a verified backup."""
    with operation_lock(directory):
        recover_initialization(directory)
        if has_vault(directory):
            with open_verified_vault(directory):
                marker = json.loads(
                    (directory / MARKER_NAME).read_text(encoding="utf-8")
                )
            if marker.get("cleanup_pending") and apply:
                _cleanup_sources(directory, marker)
            return {
                "status": "cleanup_pending"
                if marker.get("cleanup_pending")
                else "already_migrated"
            }
        baseline = _read_baseline(directory)
        counts = {}
        for revision in baseline:
            counts[revision.kind] = counts.get(revision.kind, 0) + 1
        sources = [name for name in LEGACY_FILES if (directory / name).is_file()]
        if not sources:
            raise VaultError("vault_no_legacy_sources")
        if not apply:
            return {"status": "preview", "objects": counts, "sources": sources}

        legacy_backup = _create_archive(directory)
        with open_backup_archive(legacy_backup) as archive:
            for name in sources:
                archived = archive.extractfile(name)
                if archived is None:
                    raise VaultError("vault_legacy_backup_verification_failed")
                with archived:
                    if archived.read() != (directory / name).read_bytes():
                        raise VaultError("vault_legacy_source_changed")
        if baseline != _read_baseline(directory):
            raise VaultError("vault_legacy_source_changed")
        publish_new_vault(directory, baseline)
        marker = json.loads((directory / MARKER_NAME).read_text(encoding="utf-8"))
        _cleanup_sources(directory, marker)
        return {"status": "migrated", "objects": counts}


def _read_baseline(directory: Path) -> list[RevisionWrite]:
    paths = {name: directory / name for name in LEGACY_FILES}
    for path in paths.values():
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise VaultError("vault_legacy_source_invalid")
    servers = (
        parse_inventory(paths["servers.toml"].read_text(encoding="utf-8")).servers
        if paths["servers.toml"].exists()
        else []
    )
    services = (
        parse_services_config(
            paths["services.toml"].read_text(encoding="utf-8")
        ).services
        if paths["services.toml"].exists()
        else []
    )
    targets = (
        parse_deploy_targets(
            paths["deploy_targets.toml"].read_text(encoding="utf-8"), allow_empty=True
        )
        if paths["deploy_targets.toml"].exists()
        else {}
    )
    credentials = (
        dotenv_values(paths["secrets.env"], interpolate=False, encoding="utf-8")
        if paths["secrets.env"].exists()
        else {}
    )
    if any(
        not SECRET_NAME.fullmatch(name) or not value
        for name, value in credentials.items()
    ):
        raise VaultError("vault_legacy_credential_invalid")
    server_names = {server.name for server in servers}
    for service in services:
        if service.credential_ref or service.password_env not in credentials:
            raise VaultError("vault_legacy_service_credential_invalid")
        if service.server and service.server not in server_names:
            raise VaultError("vault_legacy_service_server_invalid")
    return [
        *(
            RevisionWrite("server", server.name, None, server.model_dump(mode="json"))
            for server in servers
        ),
        *(
            RevisionWrite(
                "service", service.name, None, service.model_dump(mode="json")
            )
            for service in services
        ),
        *(
            RevisionWrite("deploy_target", name, None, asdict(target))
            for name, target in targets.items()
        ),
        *(
            RevisionWrite("credential", name, None, value)
            for name, value in credentials.items()
        ),
    ]


def _cleanup_sources(directory: Path, marker: dict) -> None:
    for name in LEGACY_FILES:
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise VaultError("vault_cleanup_pending")
        path.unlink(missing_ok=True)
    sync_directory(directory)
    marker["cleanup_pending"] = False
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=".vault-marker-", delete=False
    ) as stream:
        marker_stage = Path(stream.name)
        stream.write(json.dumps(marker).encode())
        stream.flush()
        os.fsync(stream.fileno())
    marker_stage.replace(directory / MARKER_NAME)
    sync_directory(directory)
