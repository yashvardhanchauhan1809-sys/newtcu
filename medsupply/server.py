"""Read-only HTTP server for the MedSupply dashboard, built on the standard library.

Only ``GET`` and ``HEAD`` are accepted. Responses come from a fixed set of files and one
document computed at start-up, so request input never reaches the file system. Requests
whose ``Host`` header does not name an allowed host are refused, which blocks DNS-rebinding
attacks against a server listening on the local machine.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable, Mapping
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Final, cast
from urllib.parse import urlsplit

log = logging.getLogger("medsupply.server")

LOCAL_BIND_ADDRESSES: Final = frozenset({"127.0.0.1", "localhost", "::1"})
LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "[::1]"})
CONTENT_TYPES: Final = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}
SECURITY_HEADERS: Final = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self' data:; base-uri 'none'; object-src 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cache-Control": "no-store",
}

Asset = tuple[bytes, str]


def load_assets(root: Path) -> dict[str, Asset]:
    """Read every publishable file under ``root`` once, keyed by its URL path."""
    assets: dict[str, Asset] = {}
    for path in sorted(root.rglob("*")):
        content_type = CONTENT_TYPES.get(path.suffix)
        if path.is_file() and content_type is not None:
            assets["/" + path.relative_to(root).as_posix()] = (path.read_bytes(), content_type)
    if "/index.html" in assets:
        assets["/"] = assets["/index.html"]
    return assets


class DashboardServer(ThreadingHTTPServer):
    """Threaded server that holds the precomputed payload and the static assets."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        *,
        payload: bytes,
        assets: Mapping[str, Asset],
        allowed_hosts: Iterable[str] = (),
    ) -> None:
        """Bind the server and keep the payload, assets and allowed host names."""
        super().__init__(address, DashboardHandler)
        self.payload = payload
        self.assets = dict(assets)
        env_hosts = {
            h.strip().lower()
            for h in (
                os.environ.get("RENDER_EXTERNAL_HOSTNAME", ""),
                *os.environ.get("ALLOWED_HOSTS", "").split(","),
            )
            if h.strip()
        }
        self.allowed_hosts = (
            LOOPBACK_HOSTS
            | frozenset(h.lower() for h in allowed_hosts)
            | frozenset(env_hosts)
        )


class DashboardHandler(BaseHTTPRequestHandler):
    """Serves the dashboard. Each request is answered from memory."""

    server_version = "MedSupply"
    sys_version = ""
    timeout = 10.0  # seconds; stops slow clients holding a thread indefinitely

    def do_GET(self) -> None:
        """Answer a GET request."""
        self._respond(send_body=True)

    def do_HEAD(self) -> None:
        """Answer a HEAD request with headers only."""
        self._respond(send_body=False)

    def _reject(self) -> None:
        self._send(
            HTTPStatus.METHOD_NOT_ALLOWED,
            _json({"error": "method not allowed"}),
            "application/json",
            send_body=True,
            extra={"Allow": "GET, HEAD"},
        )

    # HTTP method names are fixed by http.server, so their casing cannot change.
    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _reject  # noqa: N815

    def _respond(self, *, send_body: bool) -> None:
        server = cast(DashboardServer, self.server)
        if not _host_allowed(self.headers.get("Host", ""), server.allowed_hosts):
            self._send(
                HTTPStatus.FORBIDDEN,
                _json({"error": "host not allowed"}),
                "application/json",
                send_body=send_body,
            )
            return
        path = urlsplit(self.path).path
        if path == "/api/snapshot":
            self._send(HTTPStatus.OK, server.payload, "application/json", send_body=send_body)
        elif path == "/api/health":
            self._send(
                HTTPStatus.OK, _json({"status": "ok"}), "application/json", send_body=send_body
            )
        elif path in server.assets:
            body, content_type = server.assets[path]
            self._send(HTTPStatus.OK, body, content_type, send_body=send_body)
        else:
            self._send(
                HTTPStatus.NOT_FOUND,
                _json({"error": "not found"}),
                "application/json",
                send_body=send_body,
            )

    def _send(
        self,
        status: HTTPStatus,
        body: bytes,
        content_type: str,
        *,
        send_body: bool,
        extra: Mapping[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in {**SECURITY_HEADERS, **(extra or {})}.items():
            self.send_header(name, value)
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        """Send request logs to the logging system."""
        log.info("%s - %s", self.address_string(), format % args)


def _host_allowed(host_header: str, allowed: frozenset[str]) -> bool:
    """True when the Host header names an allowed host, with or without a port."""
    if host_header.startswith("["):
        name = host_header[: host_header.find("]") + 1]
    else:
        name = host_header.rpartition(":")[0] or host_header
    return name.lower() in allowed


def _json(document: Mapping[str, object]) -> bytes:
    return json.dumps(document).encode("utf-8")
