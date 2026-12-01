"""Serve a loopback-only view of the private topology and service inventory."""

import json
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from private_config_report import build_private_config_report

ROOT = Path(__file__).resolve().parents[2]
PRIVATE = ROOT / "config/private"
PAGE = ROOT / "scripts/workbench/index.html"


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
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
