"""Browser tests. They run only when Playwright and a Chromium build are installed."""

import json
import threading
import unittest
from datetime import date

from medsupply.loader import load_network
from medsupply.paths import SAMPLE_DATA_DIR, STATIC_DIR
from medsupply.server import DashboardServer, load_assets
from medsupply.snapshot import build_snapshot

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # Playwright is an optional development dependency.
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright is not installed")
class DashboardBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        snapshot = build_snapshot(load_network(SAMPLE_DATA_DIR), today=date(2026, 12, 9))
        cls.server = DashboardServer(
            ("127.0.0.1", 0),
            payload=json.dumps(snapshot).encode("utf-8"),
            assets=load_assets(STATIC_DIR),
        )
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/"
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as exc:  # the browser binary is not installed
            cls.playwright.stop()
            cls.server.shutdown()
            raise unittest.SkipTest(f"chromium unavailable: {exc}") from exc

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def test_dashboard_renders_without_script_errors(self) -> None:
        page = self.browser.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )
        page.goto(self.url)
        page.wait_for_selector("#kpis li")
        self.assertEqual(page.locator("#kpis li").count(), 4)
        self.assertIn("Simulated data as of", page.inner_text("#status"))
        self.assertEqual(errors, [])
        page.close()

    def test_choosing_a_medicine_updates_the_chart_description(self) -> None:
        page = self.browser.new_page()
        page.goto(self.url)
        page.wait_for_selector("#chart-summary:not(:empty)")
        page.select_option("#medicine-select", label="Medicine Z")
        page.wait_for_function(
            "document.querySelector('#chart-summary').textContent.includes('Medicine Z')"
        )
        page.close()
