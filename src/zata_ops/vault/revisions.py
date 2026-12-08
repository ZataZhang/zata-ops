"""Atomic configuration changes and metadata-only revision reads."""

from __future__ import annotations

import os
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from sqlite3 import Connection
from uuid import uuid4

from zata_ops.vault.unlock import VaultError


@dataclass(frozen=True)
class RevisionWrite:
    """A validated object replacement, or a tombstone when payload is absent."""

    kind: str
    name: str
    expected_revision: str | None
    payload: object | None


def apply_change(
    database: Connection, writes: list[RevisionWrite], *, source: str, action: str
) -> str | None:
    """Commit prevalidated replacements as one change, checking current revisions."""
    if len({(write.kind, write.name) for write in writes}) != len(writes):
        raise VaultError("vault_duplicate_change_object")
    with database:
        database.execute("BEGIN IMMEDIATE")
        change_id = uuid4().hex
        database.execute(
            "INSERT INTO config_changes "
            "(change_id, occurred_at, actor, source, action) VALUES (?, ?, ?, ?, ?)",
            (
                change_id,
                datetime.now(timezone.utc).isoformat(),
                str(os.getuid()),
                source,
                action,
            ),
        )
        changed = False
        for write in writes:
            if _write_revision(database, write, change_id):
                changed = True
        if not changed:
            database.rollback()
            return None
    return change_id


def _write_revision(database: Connection, write: RevisionWrite, change_id: str) -> bool:
    current = database.execute(
        "SELECT e.entry_id, r.revision_id, r.version, r.payload, r.deleted "
        "FROM config_entries e JOIN config_revisions r "
        "ON r.revision_id = e.current_revision_id WHERE e.kind = ? AND e.name = ?",
        (write.kind, write.name),
    ).fetchone()
    current_revision = current[1] if current else None
    if write.expected_revision != current_revision:
        raise VaultError("vault_version_conflict")
    deleted = write.payload is None
    canonical_payload = json.dumps(
        write.payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    if current is None and deleted:
        raise VaultError("vault_object_not_found")
    if current and current[3:] == (canonical_payload, int(deleted)):
        return False

    revision_id = uuid4().hex
    entry_id = current[0] if current else uuid4().hex
    if current is None:
        database.execute(
            "INSERT INTO config_entries VALUES (?, ?, ?, ?)",
            (entry_id, write.kind, write.name, revision_id),
        )
    database.execute(
        "INSERT INTO config_revisions VALUES (?, ?, ?, ?, ?, ?)",
        (
            revision_id,
            entry_id,
            current[2] + 1 if current else 1,
            change_id,
            canonical_payload,
            int(deleted),
        ),
    )
    if current:
        database.execute(
            "UPDATE config_entries SET current_revision_id = ? WHERE entry_id = ?",
            (revision_id, entry_id),
        )
    return True


@dataclass(frozen=True)
class CurrentRevision:
    """State used by an optimistic write preview."""

    revision_id: str
    version: int
    payload: object | None


def current_revision(
    database: Connection, kind: str, name: str
) -> CurrentRevision | None:
    """Return the current revision, including a tombstone if present."""
    row = database.execute(
        "SELECT r.revision_id, r.version, r.payload FROM config_entries e "
        "JOIN config_revisions r ON r.revision_id = e.current_revision_id "
        "WHERE e.kind = ? AND e.name = ?",
        (kind, name),
    ).fetchone()
    return CurrentRevision(row[0], row[1], json.loads(row[2])) if row else None


def current_objects(database: Connection, kind: str) -> list[object]:
    """Load active object payloads without including tombstones."""
    return [
        json.loads(payload)
        for (payload,) in database.execute(
            "SELECT r.payload FROM config_entries e JOIN config_revisions r "
            "ON r.revision_id = e.current_revision_id WHERE e.kind = ? "
            "AND r.deleted = 0 ORDER BY e.name",
            (kind,),
        )
    ]


@dataclass(frozen=True)
class HistoryQuery:
    """Filters and cursor for a page of configuration changes."""

    kind: str | None = None
    name: str | None = None
    after: int = 0
    limit: int = 50


def read_history(database: Connection, query: HistoryQuery) -> dict[str, object]:
    """Return revision metadata without exposing stored configuration values.

    Args:
        database: Open local vault database.
        query: Object filters, sequence cursor and page size.

    Returns:
        Revision metadata and the cursor for the next page.
    """
    kind, name, after, limit = query.kind, query.name, query.after, query.limit
    changes = database.execute(
        "SELECT c.sequence FROM config_changes c WHERE c.sequence > ? "
        "AND ((? IS NULL AND ? IS NULL AND c.action = 'restore') OR "
        "EXISTS (SELECT 1 FROM config_revisions r JOIN config_entries e "
        "ON e.entry_id = r.entry_id WHERE r.change_id = c.change_id "
        "AND (? IS NULL OR e.kind = ?) AND (? IS NULL OR e.name = ?))) "
        "ORDER BY c.sequence LIMIT ?",
        (after, kind, name, kind, kind, name, name, limit + 1),
    ).fetchall()
    events = []
    for (sequence,) in changes[:limit]:
        rows = database.execute(
            "SELECT c.sequence, c.change_id, c.occurred_at, c.actor, c.source, c.action, "
            "e.kind, e.name, r.version, r.deleted, "
            "CASE WHEN e.kind != 'credential' THEN r.payload END, "
            "CASE WHEN e.kind != 'credential' THEN prior.payload END "
            "FROM config_changes c LEFT JOIN config_revisions r ON r.change_id = c.change_id "
            "LEFT JOIN config_entries e ON e.entry_id = r.entry_id "
            "LEFT JOIN config_revisions prior ON prior.entry_id = r.entry_id "
            "AND prior.version = r.version - 1 WHERE c.sequence = ? "
            "AND (? IS NULL OR e.kind = ?) AND (? IS NULL OR e.name = ?) "
            "ORDER BY e.kind, e.name",
            (sequence, kind, kind, name, name),
        ).fetchall()
        for row in rows:
            event = dict(
                zip(
                    (
                        "sequence",
                        "change_id",
                        "occurred_at",
                        "actor",
                        "source",
                        "action",
                        "kind",
                        "name",
                        "version",
                        "deleted",
                    ),
                    row[:10],
                )
            )
            event["occurred_at_local"] = (
                datetime.fromisoformat(event["occurred_at"]).astimezone().isoformat()
            )
            if event["version"] is not None:
                event["previous_version"] = event["version"] - 1 or None
            if event["kind"] == "credential":
                event["changed_fields"] = ["credential"]
            elif event["kind"] is not None:
                latest = json.loads(row[10] or "null") or {}
                previous = json.loads(row[11] or "null") or {}
                event["changed_fields"] = [
                    field
                    for field in sorted(latest.keys() | previous.keys())
                    if latest.get(field) != previous.get(field)
                ]
            events.append(event)
    return {
        "revisions": events,
        "next_after": changes[limit - 1][0] if len(changes) > limit else None,
    }
