"""Store local credentials or inject them into a command without displaying values."""

from __future__ import annotations

import argparse
import os
import getpass
import sys
import warnings
from contextlib import ExitStack
from pathlib import Path

from dotenv import dotenv_values

from zata_ops.credential_execution import (
    ExecutionOptions,
    redact_output as redact_output,
    run_with_environment,
)
from zata_ops.private_credentials import (
    SECRET_NAME,
    credential_status,
    credential_write_state,
    store_secret,
    validate_private_directory,
)


def read_hidden_secret(prompt: str) -> str:
    """Read a secret without falling back to echoed input.

    Args:
        prompt: Explanation displayed before hidden input.

    Returns:
        User-entered value.

    Raises:
        ValueError: Input is not an interactive terminal.
        getpass.GetPassWarning: Hidden input is unavailable.
    """
    if not sys.stdin.isatty():
        raise ValueError("hidden input requires a terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def run_with_credentials(
    secret_path: Path,
    bindings: dict[str, str],
    command: list[str],
    *,
    working_directory: Path | None = None,
    show_redacted_output: bool = False,
) -> int:
    """Inject selected credentials and suppress or redact child output.

    Args:
        secret_path: Private dotenv file.
        bindings: Destination environment names mapped to stored references.
        command: Command argument vector, without shell evaluation.
        working_directory: Directory the child runs in; defaults to the caller's.
        show_redacted_output: Print child stdout/stderr with injected values
            replaced by ``***`` instead of suppressing it. Literal matching only:
            a child that re-encodes a value (base64, URL escaping, splitting) can
            still leak it, so use this only with trusted commands.

    Returns:
        Child exit status, normalized to one for termination by signal.

    Raises:
        ValueError: Command, environment name, credential or directory is missing,
            or a credential is too short to redact reliably.
        OSError: Process cannot start or credentials cannot be read.
    """
    from zata_ops.vault.access import audited_delivery
    from zata_ops.vault.active import has_vault, private_operation

    with ExitStack() as operation:
        operation.enter_context(private_operation(secret_path.parent))
        if not has_vault(secret_path.parent):
            credentials = dotenv_values(
                secret_path, interpolate=False, encoding="utf-8"
            )
            if any(not credentials.get(reference) for reference in bindings.values()):
                raise ValueError("missing credential")
            return run_with_environment(
                {name: credentials[reference] for name, reference in bindings.items()},
                command,
                ExecutionOptions(
                    working_directory,
                    show_redacted_output,
                    on_child_started=operation.close,
                ),
            )
    with audited_delivery(
        secret_path.parent,
        tuple(dict.fromkeys(bindings.values())),
        action="command",
    ) as delivery:
        exit_code = run_with_environment(
            {name: delivery.values[reference] for name, reference in bindings.items()},
            command,
            ExecutionOptions(working_directory, show_redacted_output),
        )
        delivery.outcome = f"exit_{exit_code}"
        return exit_code


def main() -> int:
    """Dispatch credential operations without printing values or child output.

    Returns:
        Zero on success, one on input/storage errors, or the child exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--private-dir",
        type=Path,
        default=Path(os.environ.get("ZATA_OPS_PRIVATE_DIR", "config/private")),
    )
    commands = parser.add_subparsers(dest="action", required=True)
    set_parser = commands.add_parser("set", help="User enters a hidden value")
    set_parser.add_argument("name")
    set_parser.add_argument(
        "--stdin", action="store_true", help="Read from a trusted pipe"
    )
    commands.add_parser("list", help="List names only")
    run_parser = commands.add_parser(
        "run", help="Inject named credentials; suppress or redact child output"
    )
    run_parser.add_argument("--env", action="append", required=True, dest="names")
    run_parser.add_argument(
        "--cwd", type=Path, default=None, help="Directory the command runs in"
    )
    run_parser.add_argument(
        "--show-output",
        action="store_true",
        help="Print child output with injected values replaced by ***",
    )
    run_parser.add_argument("command", nargs=argparse.REMAINDER)
    arguments = parser.parse_args()
    try:
        validate_private_directory(arguments.private_dir)
        secret_path = arguments.private_dir / "secrets.env"
        names = (
            [arguments.name]
            if arguments.action == "set"
            else getattr(arguments, "names", [])
        )
        if any(not SECRET_NAME.fullmatch(name) for name in names):
            raise ValueError("invalid credential name")
        if arguments.action == "set":
            if arguments.stdin:
                secret_value = sys.stdin.read().removesuffix("\n")
                store_secret(secret_path, arguments.name, secret_value)
            else:
                if not sys.stdin.isatty():
                    raise ValueError("hidden input requires a terminal")
                expected = credential_write_state(secret_path, arguments.name)
                secret_value = read_hidden_secret("Credential (hidden): ")
                store_secret(
                    secret_path, arguments.name, secret_value, expected=expected
                )
            print("Credential saved; value hidden.")
            return 0
        # Disable dotenv expansion so passwords containing ${...} stay literal.
        if arguments.action == "list":
            credential_names = sorted(credential_status(secret_path))
            print(
                "\n".join(credential_names)
                if credential_names
                else "尚未保存凭据。登记数据库或服务请运行 just service-add。"
            )
            return 0
        command = arguments.command
        if command[:1] == ["--"]:
            command = command[1:]
        return run_with_credentials(
            secret_path,
            {name: name for name in names},
            command,
            working_directory=arguments.cwd,
            show_redacted_output=arguments.show_output,
        )
    except (OSError, ValueError, getpass.GetPassWarning) as error:
        if str(error) == "vault_delivery_result_not_recorded":
            print(
                "Command result audit could not be recorded; do not retry automatically.",
                file=sys.stderr,
            )
            return 1
        print(
            "Credential operation failed; check name, input, private path and command. Values hidden.",
            file=sys.stderr,
        )
        return 1
    except (KeyboardInterrupt, EOFError):
        print("Credential operation cancelled.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
