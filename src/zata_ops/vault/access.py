"""Record delivery of specific credential revisions."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from sqlite3 import Connection
from typing import Iterator
from uuid import uuid4

from zata_ops.vault.unlock import VaultError


@contextmanager
def audited_credential(
    database: Connection, name: str, *, action: str
) -> Iterator[str]:
    """Persist an attempt before yielding a credential and then record its outcome."""
    revision_id, credential_value = _read_credential(database, name)
    operation_id = uuid4().hex
    with database:
        _record_event(database, (operation_id, revision_id, action, "pending"))
    try:
        yield credential_value
    except BaseException:
        with database:
            _record_event(database, (operation_id, revision_id, action, "failed"))
        raise
    else:
        try:
            with database:
                _record_event(
                    database, (operation_id, revision_id, action, "succeeded")
                )
        except Exception:
            raise VaultError("vault_delivery_result_not_recorded") from None


def _record_event(
    database: Connection, event_fields: tuple[str, str, str, str]
) -> None:
    operation_id, revision_id, action, outcome = event_fields
    database.execute(
        "INSERT INTO credential_access_events "
        "(operation_id, revision_id, occurred_at, action, outcome, actor_uid) VALUES (?, ?, ?, ?, ?, ?)",
        (
            operation_id,
            revision_id,
            datetime.now(timezone.utc).isoformat(),
            action,
            outcome,
            str(os.getuid()),
        ),
    )


def _read_credential(database: Connection, name: str) -> tuple[str, str]:
    credential = database.execute(
        "SELECT r.revision_id, r.payload FROM config_entries e "
        "JOIN config_revisions r ON r.revision_id = e.current_revision_id "
        "WHERE e.kind = 'credential' AND e.name = ? AND r.deleted = 0",
        (name,),
    ).fetchone()
    if credential is None:
        raise VaultError("vault_credential_not_found")
    credential_value = json.loads(credential[1])
    if not isinstance(credential_value, str) or not credential_value:
        raise VaultError("vault_invalid_credential")

    return credential[0], credential_value


@dataclass
class CredentialDelivery:
    """Carry selected payloads and their terminal execution outcome."""

    values: dict[str, str] = field(repr=False)
    outcome: str = "succeeded"


@contextmanager
def audited_delivery(
    directory: Path, names: tuple[str, ...], *, action: str
) -> Iterator[CredentialDelivery]:
    """Commit all attempts before handing off credentials, then record results."""
    from zata_ops.vault.active import MARKER_NAME, open_active_vault

    operation_id = uuid4().hex
    with open_active_vault(directory) as database:
        activation_id = json.loads(
            (directory / MARKER_NAME).read_text(encoding="utf-8")
        ).get("activation_id")
        revisions = {name: _read_credential(database, name) for name in names}
        with database:
            for revision_id, _ in revisions.values():
                _record_event(database, (operation_id, revision_id, action, "pending"))
    delivery = CredentialDelivery({name: pair[1] for name, pair in revisions.items()})
    try:
        yield delivery
    except BaseException:
        delivery.outcome = "failed"
        raise
    finally:
        try:
            with open_active_vault(directory) as database:
                current_activation = json.loads(
                    (directory / MARKER_NAME).read_text(encoding="utf-8")
                ).get("activation_id")
                if current_activation != activation_id:
                    raise VaultError("vault_activation_changed")
                with database:
                    for revision_id, _ in revisions.values():
                        _record_event(
                            database,
                            (operation_id, revision_id, action, delivery.outcome),
                        )
        except Exception:
            raise VaultError("vault_delivery_result_not_recorded") from None
