"""Local database service resolution and verified credential replacement."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import tomlkit

from zata_ops.db._service_connections import DatabaseServiceConnection
from zata_ops.private_credentials import (
    SECRET_NAME,
    local_credential,
    read_hidden_secret,
    store_secret,
    validate_private_directory,
)
from zata_ops.services import ServiceConfig, load_services
from zata_ops.vault.active import has_vault, open_active_vault, private_operation


def database_aliases(directory: Path, records: list[ServiceConfig]) -> dict[str, str]:
    """Read local aliases for existing URL credentials, rejecting collisions."""
    aliases = alias_document(directory).unwrap()["aliases"]
    validate_aliases(aliases, records)
    return aliases


def alias_document(directory: Path) -> tomlkit.TOMLDocument:
    """Load the editable TOML document without following symlinks."""
    path = directory / "database-aliases.toml"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("invalid alias path")
    try:
        document = tomlkit.parse(
            path.read_text(encoding="utf-8") if path.exists() else "[aliases]\n"
        )
    except tomlkit.exceptions.TOMLKitError:
        raise ValueError("invalid alias file") from None
    if not isinstance(document.get("aliases"), dict):
        raise ValueError("missing aliases table")
    return document


def validate_aliases(aliases: dict[str, str], records: list[ServiceConfig]) -> None:
    """Check alias names and prevent ambiguous service or credential bindings."""
    if not isinstance(aliases, dict) or not all(
        name.strip() and isinstance(ref, str) and SECRET_NAME.fullmatch(ref)
        for name, ref in aliases.items()
    ):
        raise ValueError("invalid database aliases")
    if len(set(aliases.values())) != len(aliases) or any(
        entry.name in aliases or entry.password_env in aliases.values()
        for entry in records
    ):
        raise ValueError("ambiguous database alias")


@dataclass(frozen=True)
class LocalDatabase:
    """Keep the original connection representation for verified local updates."""

    directory: Path
    connection: DatabaseServiceConnection = field(repr=False)
    url: str = field(default="", repr=False)
    service: ServiceConfig | None = field(default=None, repr=False)

    @classmethod
    def resolve(cls, directory: Path, name: str) -> LocalDatabase:
        """Resolve an exact registered service or an explicitly bound URL."""
        with private_operation(directory):
            records = load_services(directory / "services.toml").services
            aliases = database_aliases(directory, records)
            if name in aliases:
                return cls.from_alias(directory, name, aliases[name])
            from zata_ops.db._service_connections import find_database_service_record

            record = find_database_service_record(records, name)
            return cls(
                directory,
                DatabaseServiceConnection(
                    name,
                    record.type,
                    record.host,
                    int(record.port),
                    record.database,
                    record.username,
                    local_credential(directory, record.password_env),
                    record.password_env,
                ),
                service=record,
            )

    @classmethod
    def from_alias(cls, directory: Path, name: str, reference: str) -> LocalDatabase:
        """Validate and resolve a URL reference without connecting to its server."""
        url = local_credential(directory, reference)
        parsed = urlsplit(url)
        engine = "postgresql" if parsed.scheme == "postgres" else parsed.scheme
        if (
            engine not in {"mysql", "postgresql"}
            or not parsed.hostname
            or not parsed.username
            or not parsed.password
            or not parsed.path[1:]
            or parsed.fragment
            or parsed.query
            or parsed.port == 0
        ):
            raise ValueError("unsupported database URL")
        return cls(
            directory,
            DatabaseServiceConnection(
                name,
                engine,
                parsed.hostname,
                parsed.port or (3306 if engine == "mysql" else 5432),
                unquote(parsed.path[1:]),
                unquote(parsed.username),
                unquote(parsed.password),
                reference,
            ),
            url=url,
        )

    def prompt(self) -> DatabaseServiceConnection:
        """Prompt only on a terminal, failing closed if echo cannot be disabled."""
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise ValueError("interactive terminal required")
        current = self.connection
        print(
            f"账号（回车保留 {current.username}）：",
            file=sys.stderr,
            end="",
            flush=True,
        )
        username = input().strip() or current.username
        password = read_hidden_secret("新密码：")
        if not password or password != read_hidden_secret("再次输入新密码："):
            raise ValueError("password mismatch")
        return replace(current, username=username, password=password)

    def save(self, verified: DatabaseServiceConnection) -> None:
        """Reject stale edits, back up and persist verified local credentials."""
        from zata_ops.private_config_backup import backup_open_vault
        from zata_ops.vault.revisions import (
            RevisionWrite,
            apply_change,
            current_revision,
        )
        from zata_ops.vault.validation import validate_replacement

        directory = self.directory
        if not has_vault(directory):
            validate_private_directory(directory)
        with private_operation(directory):
            if self.resolve(directory, verified.service_name) != self:
                raise ValueError("configuration changed")
            secret_path = directory / "secrets.env"
            if self.url:
                parsed = urlsplit(self.url)
                authority = parsed.netloc.rsplit("@", 1)[1]
                login = f"{quote(verified.username,safe='')}:{quote(verified.password,safe='')}"
                store_secret(
                    secret_path,
                    verified.password_env,
                    parsed._replace(netloc=f"{login}@{authority}").geturl(),
                )
            elif verified.username == self.connection.username:
                store_secret(secret_path, verified.password_env, verified.password)
            else:
                if not has_vault(directory) or not self.service:
                    raise ValueError("account change requires vault")
                fields = self.service.model_dump(mode="json")
                fields["username"] = verified.username
                with open_active_vault(directory) as database:
                    writes = []
                    for kind, name, payload in (
                        ("credential", verified.password_env, verified.password),
                        ("service", verified.service_name, fields),
                    ):
                        current = current_revision(database, kind, name)
                        if current is None:
                            raise ValueError("missing revision")
                        writes.append(
                            validate_replacement(
                                database,
                                RevisionWrite(kind, name, current.revision_id, payload),
                            )
                        )
                    backup_open_vault(directory, database)
                    apply_change(
                        database, writes, source="service", action="credentials"
                    )
