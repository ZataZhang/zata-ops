"""Write a value to a local system clipboard using a pipe."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

from zata_ops.vault.unlock import VaultError


def clipboard_command() -> list[str]:
    """Return the command for an available local clipboard session."""
    candidates: list[list[str]] = []
    if sys.platform == "darwin":
        candidates.append(["pbcopy"])
    if sys.platform == "linux":
        if os.environ.get("WAYLAND_DISPLAY"):
            candidates.append(["wl-copy"])
        if os.environ.get("DISPLAY"):
            candidates.append(["xclip", "-selection", "clipboard"])
    for arguments in candidates:
        executable = shutil.which(arguments[0])
        if executable:
            return [executable, *arguments[1:]]
    raise VaultError("vault_clipboard_unavailable")


def copy_to_clipboard(arguments: list[str], credential_value: str) -> None:
    """Pass the credential over stdin without printing subprocess output."""
    result = subprocess.run(
        arguments,
        input=credential_value.encode("utf-8"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if result.returncode:
        raise VaultError("vault_clipboard_write_failed")
