"""Preview and commit configuration changes through the active encrypted store."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from zata_ops.private_config_backup import backup_open_vault
from zata_ops.vault.active import MARKER_NAME, open_active_vault
from zata_ops.vault.revisions import RevisionWrite, apply_change, current_revision
from zata_ops.vault.unlock import VaultError
from zata_ops.vault.validation import dependent_services, validate_replacement


@dataclass(frozen=True)
class WriteRequest:
    """Object selector, proposed operation and optional optimistic commit guard."""

    kind: str
    name: str
    action: str
    payload: object | None = None
    expected_version: int | None = None
    guard: str | None = None
    restore_version: int | None = None
    field: str | None = None
    confirm_secret_restore: bool = False


def preview_or_apply(directory: Path, request: WriteRequest, *, apply: bool) -> dict:
    """Validate and preview a change, or back up and commit the exact preview."""
    with open_active_vault(directory) as database:
        current = current_revision(database, request.kind, request.name)
        version = current.version if current else None
        if request.action == "create":
            if current and current.payload is not None:
                raise VaultError("vault_object_already_exists")
            payload = request.payload
        else:
            if current is None or current.payload is None:
                raise VaultError("vault_object_not_found")
            if version != request.expected_version:
                raise VaultError("vault_version_conflict")
            if request.action == "update":
                if not isinstance(current.payload, dict) or not isinstance(
                    request.payload, dict
                ):
                    raise VaultError("vault_invalid_patch")
                payload = current.payload | request.payload
            elif request.action == "rollback":
                row = database.execute(
                    "SELECT r.payload FROM config_revisions r JOIN config_entries e "
                    "ON e.entry_id = r.entry_id WHERE e.kind=? AND e.name=? AND r.version=? "
                    "AND r.deleted=0",
                    (request.kind, request.name, request.restore_version),
                ).fetchone()
                if row is None:
                    raise VaultError("vault_revision_not_found")
                payload = json.loads(row[0])
                if request.field:
                    if (
                        not isinstance(current.payload, dict)
                        or not isinstance(payload, dict)
                        or request.field == "name"
                        or request.field not in payload
                    ):
                        raise VaultError("vault_invalid_rollback_field")
                    payload = current.payload | {request.field: payload[request.field]}
                if (
                    request.kind == "credential"
                    and apply
                    and not request.confirm_secret_restore
                ):
                    raise VaultError("vault_confirm_local_secret_restore_required")
            else:
                payload = None
        replacement = validate_replacement(
            database,
            RevisionWrite(
                request.kind,
                request.name,
                current.revision_id if current else None,
                payload,
            ),
        )
        marker = json.loads((directory / MARKER_NAME).read_text(encoding="utf-8"))
        activation = marker.get("activation_id")
        if not activation:
            raise VaultError("vault_activation_id_missing")
        guard = hashlib.sha256(
            json.dumps(
                [
                    activation,
                    request.action,
                    request.kind,
                    request.name,
                    replacement.expected_revision,
                    request.restore_version,
                    request.field,
                    replacement.payload if request.kind != "credential" else None,
                ],
                sort_keys=True,
            ).encode()
        ).hexdigest()
        details = (
            {"remote_state_not_changed": True}
            if request.kind == "credential" and request.action == "rollback"
            else {}
        )
        if not apply:
            previous = current.payload if current else None
            before = previous if isinstance(previous, dict) else {}
            after = replacement.payload if isinstance(replacement.payload, dict) else {}
            fields = sorted(
                key
                for key in before.keys() | after.keys()
                if before.get(key) != after.get(key)
            )
            if request.kind == "credential" and previous != replacement.payload:
                fields = ["credential"]
            linked = [
                {"kind": kind, "name": after[field_name]}
                for kind, field_name in (
                    ("server", "server"),
                    ("credential", "password_env"),
                )
                if request.kind == "service" and after.get(field_name)
            ]
            return {
                "action": request.action,
                "kind": request.kind,
                "name": request.name,
                "version": version,
                "write_guard": guard,
                "previous_state": (
                    "missing"
                    if current is None
                    else "tombstone"
                    if previous is None
                    else "active"
                ),
                "creates_tombstone": request.action == "delete",
                "fields": fields,
                "dependencies": linked,
                "affected_objects": [
                    {"kind": request.kind, "name": request.name},
                    *dependent_services(database, request.kind, request.name),
                ],
                **details,
            }
        if request.guard != guard:
            raise VaultError("vault_version_conflict")
        if current is None or current.payload != replacement.payload:
            backup_open_vault(directory, database)
        change_id = apply_change(
            database, [replacement], source="vault", action=request.action
        )
        return {
            "action": request.action,
            "change_id": change_id,
            "changed": change_id is not None,
            **details,
        }
