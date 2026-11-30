"""Validate vault replacements using the existing configuration contracts."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from sqlite3 import Connection

from zata_ops.deploy.targets import validate_target_record
from zata_ops.inventory import ServerConfig
from zata_ops.services import ServiceConfig
from zata_ops.vault.revisions import RevisionWrite, current_objects
from zata_ops.vault.unlock import VaultError


class VaultReferenceError(VaultError):
    """A removal was blocked by active named dependents."""

    def __init__(self, references: list[dict[str, str]]) -> None:
        super().__init__("vault_object_is_referenced")
        self.references = references


def dependent_services(
    database: Connection, kind: str, name: str
) -> list[dict[str, str]]:
    """Return metadata for services referencing a server or credential."""
    field = {"server": "server", "credential": "password_env"}.get(kind)
    if field is None:
        return []
    return [
        {"kind": "service", "name": service["name"]}
        for service in current_objects(database, "service")
        if service[field] == name
    ]


def validate_replacement(database: Connection, write: RevisionWrite) -> RevisionWrite:
    """Normalize the payload and reject operations that break current references."""
    kind, name, payload = write.kind, write.name, write.payload
    if kind not in {"server", "service", "deploy_target", "credential"}:
        raise VaultError("vault_invalid_object_kind")
    if not name or any(ord(character) < 32 for character in name):
        raise VaultError("vault_invalid_object_name")
    if payload is None:
        references = dependent_services(database, kind, name)
        if references:
            raise VaultReferenceError(references)
        return write

    if kind == "credential":
        from zata_ops.private_credentials import SECRET_NAME

        if (
            not SECRET_NAME.fullmatch(name)
            or not isinstance(payload, str)
            or not payload
        ):
            raise VaultError("vault_invalid_credential")
        return write
    if not isinstance(payload, dict) or payload.get("name", name) != name:
        raise VaultError("vault_invalid_object_payload")
    fields = {**payload, "name": name}
    if kind == "server":
        fields = ServerConfig.model_validate_json(json.dumps(fields)).model_dump(
            mode="json"
        )
    elif kind == "service":
        from zata_ops.vault.revisions import current_revision

        service = ServiceConfig.model_validate(fields)
        if service.credential_ref:
            raise VaultError("vault_remote_credential_unsupported")
        references = (("server", service.server), ("credential", service.password_env))
        for reference_kind, reference_name in references:
            if reference_name:
                reference = current_revision(database, reference_kind, reference_name)
                if reference is None or reference.payload is None:
                    raise VaultError("vault_missing_reference")
        if any(
            entry["name"] != name and entry["password_env"] == service.password_env
            for entry in current_objects(database, "service")
        ):
            raise VaultError("vault_credential_already_linked")
        fields = service.model_dump(mode="json")
    else:
        fields = asdict(validate_target_record(fields))
    return RevisionWrite(kind, name, write.expected_revision, fields)


def register_service_in_vault(
    directory: Path, service: ServiceConfig, password: str | None
) -> None:
    """Save a service and optional new credential in one encrypted transaction."""
    from zata_ops.private_config_backup import backup_open_vault
    from zata_ops.vault.active import open_active_vault
    from zata_ops.vault.revisions import apply_change, current_revision

    with open_active_vault(directory) as database:
        existing = current_revision(database, "service", service.name)
        if existing and existing.payload is not None:
            raise VaultError("vault_object_already_exists")
        if service.credential_ref or not service.password_env:
            raise VaultError("vault_missing_reference")
        if any(
            entry["password_env"] == service.password_env
            for entry in current_objects(database, "service")
        ):
            raise VaultError("vault_credential_already_linked")
        if service.server:
            server = current_revision(database, "server", service.server)
            if server is None or server.payload is None:
                raise VaultError("vault_missing_reference")
        credential = current_revision(database, "credential", service.password_env)
        writes = []
        if password is None:
            if credential is None or credential.payload is None:
                raise VaultError("vault_missing_reference")
        else:
            if credential and credential.payload is not None:
                raise VaultError("vault_object_already_exists")
            writes.append(
                validate_replacement(
                    database,
                    RevisionWrite(
                        "credential",
                        service.password_env,
                        credential.revision_id if credential else None,
                        password,
                    ),
                )
            )
        writes.append(
            RevisionWrite(
                "service",
                service.name,
                existing.revision_id if existing else None,
                service.model_dump(mode="json"),
            )
        )
        backup_open_vault(directory, database)
        apply_change(database, writes, source="service", action="register")
