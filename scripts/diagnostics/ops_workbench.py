"""Serve a loopback-only view of the private topology and service inventory."""

import json
import re
import webbrowser
from contextlib import suppress
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

from private_config_report import build_private_config_report
from zata_ops.vault.active import has_vault, open_active_vault
from zata_ops.vault.revisions import HistoryQuery, read_history

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "config/private"
PAGE = ROOT / "scripts/workbench/index.html"


def _configuration_history() -> dict:
    if not has_vault(PRIVATE):
        return {"status": "not_configured", "revisions": []}
    try:
        with open_active_vault(PRIVATE) as database:
            database.execute("BEGIN")
            revisions = []
            cursor = 0
            while cursor is not None:
                page = read_history(database, HistoryQuery(after=cursor, limit=200))
                revisions.extend(page["revisions"])
                cursor = page["next_after"]
    except (OSError, ValueError, RuntimeError):
        return {"status": "unavailable", "revisions": []}
    fields = ("kind", "name", "action", "version", "changed_fields", "occurred_at")
    return {
        "status": "available",
        "revisions": [
            {field: revision.get(field) for field in fields} for revision in revisions
        ],
    }


def _software_updates() -> dict:
    index_path = PRIVATE / "software-watch/README.md"
    try:
        index_text = index_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"status": "not_configured", "records": []}
    except (OSError, ValueError):
        return {"status": "unavailable", "records": []}
    pattern = (
        r"^\| ([^|\n]+?) \| \[[^\]\n]+\]\(([\w.-]+\.md)\) \| "
        r"([^|\n]+?) \| (\d{4}-\d{2}-\d{2}) \|$"
    )
    return {
        "status": "available",
        "records": [
            {"name": name, "file": filename, "summary": summary, "date": date}
            for name, filename, summary, date in re.findall(pattern, index_text, re.M)
        ],
    }


class WorkbenchHandler(BaseHTTPRequestHandler):
    """Handle read-only requests for the local workbench."""

    def do_GET(self) -> None:  # noqa: N802
        """Return the requested workbench resource."""
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            self.send_error(403)
            return
        try:
            if self.path == "/":
                content = PAGE.read_bytes()
                mime = "text/html"
            elif self.path == "/topology":
                content = (PRIVATE / "server-status.html").read_bytes()
                mime = "text/html"
            elif self.path == "/inventory":
                report = build_private_config_report(PRIVATE, ROOT)
                fields = (
                    "name",
                    "type",
                    "server",
                    "port",
                    "database",
                    "password_configured",
                )
                services = [
                    {key: service.get(key) for key in fields}
                    for service in report["services"]["records"]
                ]
                content = json.dumps(
                    {
                        "services": services,
                        "read_at": datetime.now()
                        .astimezone()
                        .isoformat(timespec="seconds"),
                    }
                ).encode()
                mime = "application/json"
            elif self.path == "/changes":
                content = json.dumps(
                    {
                        "configuration": _configuration_history(),
                        "software": _software_updates(),
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                mime = "application/json"
            else:
                self.send_error(404)
                return
        except FileNotFoundError:
            self.send_error(404)
            return
        except (OSError, ValueError, RuntimeError):
            self.send_error(503)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    options = parser.parse_args()
    port_file = PRIVATE / ".workbench-port"
    port = options.port or (
        int(port_file.read_text(encoding="utf-8")) if port_file.exists() else 0
    )
    with HTTPServer(("127.0.0.1", port), WorkbenchHandler) as server:
        port_file.write_text(str(server.server_port), encoding="utf-8")
        workbench_url = f"http://127.0.0.1:{server.server_port}/"
        print(workbench_url, flush=True)
        Thread(target=webbrowser.open, args=(workbench_url,), daemon=True).start()
        with suppress(KeyboardInterrupt):
            server.serve_forever()
