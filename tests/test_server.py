import http.client
import json
import threading
import unittest
from datetime import date

from medsupply.loader import load_network
from medsupply.paths import SAMPLE_DATA_DIR, STATIC_DIR
from medsupply.server import DashboardServer, _host_allowed, load_assets
from medsupply.snapshot import build_snapshot


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        snapshot = build_snapshot(load_network(SAMPLE_DATA_DIR), today=date(2026, 12, 9))
        cls.server = DashboardServer(
            ("127.0.0.1", 0),
            payload=json.dumps(snapshot).encode("utf-8"),
            assets=load_assets(STATIC_DIR),
        )
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def request(
        self, method: str, path: str, host: str | None = None
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, headers={"Host": host} if host else {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_index_page_is_served_with_security_headers(self) -> None:
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn(b'<html lang="en">', body)

    def test_snapshot_endpoint_returns_the_analysis(self) -> None:
        status, headers, body = self.request("GET", "/api/snapshot?cache=1")
        self.assertEqual((status, headers["Content-Type"]), (200, "application/json"))
        self.assertIn("transfers", json.loads(body))

    def test_head_requests_have_headers_but_no_body(self) -> None:
        status, headers, body = self.request("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertGreater(int(headers["Content-Length"]), 0)
        self.assertEqual(body, b"")

    def test_scripts_are_served_as_javascript_modules(self) -> None:
        status, headers, _ = self.request("GET", "/js/main.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")

    def test_health_endpoint(self) -> None:
        self.assertEqual(self.request("GET", "/api/health")[0], 200)

    def test_write_methods_are_refused(self) -> None:
        status, headers, _ = self.request("POST", "/api/snapshot")
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "GET, HEAD")

    def test_unknown_and_traversal_paths_are_not_found(self) -> None:
        for path in ("/nope", "/../medsupply/cli.py", "/static/app.js"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_foreign_host_header_is_refused(self) -> None:
        # DNS rebinding: a page on another domain must not be able to read the dashboard.
        self.assertEqual(self.request("GET", "/api/snapshot", host="evil.example")[0], 403)

    def test_loopback_host_names_are_accepted(self) -> None:
        self.assertEqual(self.request("GET", "/", host=f"localhost:{self.port}")[0], 200)


class HostCheckTests(unittest.TestCase):
    def test_names_are_matched_without_ports(self) -> None:
        allowed = frozenset({"127.0.0.1", "localhost", "[::1]", "lan-box"})
        self.assertTrue(_host_allowed("127.0.0.1:8000", allowed))
        self.assertTrue(_host_allowed("[::1]:8000", allowed))
        self.assertTrue(_host_allowed("LAN-BOX", allowed))
        self.assertFalse(_host_allowed("evil.example:80", allowed))
        self.assertFalse(_host_allowed("", allowed))
