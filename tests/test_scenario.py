import json
import unittest
from datetime import date, timedelta

from medsupply.loader import load_network
from medsupply.paths import SAMPLE_DATA_DIR
from medsupply.snapshot import build_snapshot

AS_OF = date(2026, 12, 9)


class ProblemStatementScenarioTests(unittest.TestCase):
    """The worked example from the brief, run on the bundled records."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.net = load_network(SAMPLE_DATA_DIR)
        cls.snapshot = build_snapshot(cls.net, today=AS_OF)
        cls.lines = {(r["facility"], r["medicine"]): r for r in cls.snapshot["inventory"]}

    def test_stock_levels_match_the_brief(self) -> None:
        expected = {
            ("A", "X"): 5, ("B", "X"): 100, ("C", "X"): 20,
            ("A", "Y"): 80, ("B", "Y"): 10, ("C", "Y"): 15,
            ("A", "Z"): 20, ("B", "Z"): 15, ("C", "Z"): 120,
        }  # fmt: skip
        for pair, units in expected.items():
            self.assertEqual(self.lines[pair]["usable_units"], units, pair)

    def test_facility_a_runs_out_of_medicine_x_in_about_four_days(self) -> None:
        line = self.lines[("A", "X")]
        self.assertEqual(line["status"], "critical")
        self.assertTrue(3.5 <= line["cover"] <= 5.0)

    def test_facility_b_has_enough_x_but_some_would_expire_unused(self) -> None:
        line = self.lines[("B", "X")]
        self.assertEqual(line["status"], "healthy")
        self.assertGreater(line["waste"], 0)

    def test_platform_proposes_moving_x_from_b_to_a(self) -> None:
        moves = [
            (t["source"], t["target"]) for t in self.snapshot["transfers"] if t["medicine"] == "X"
        ]
        self.assertEqual(moves, [("B", "A")])

    def test_every_shortage_has_why_affected_and_action(self) -> None:
        shortages = [
            r
            for r in self.snapshot["recommendations"]
            if r["kind"] in {"Prevent stockout", "Stock warning"}
        ]
        self.assertTrue(shortages)
        for rec in shortages:
            for field in ("why", "affected", "action"):
                self.assertTrue(rec[field].strip(), field)

    def test_the_snapshot_is_plain_json_and_deterministic(self) -> None:
        self.assertEqual(
            json.dumps(self.snapshot, sort_keys=True),
            json.dumps(build_snapshot(self.net, today=AS_OF), sort_keys=True),
        )

    def test_stale_records_raise_a_data_quality_warning(self) -> None:
        stale = build_snapshot(self.net, today=AS_OF + timedelta(days=10))
        self.assertIn("Data quality", [r["kind"] for r in stale["recommendations"]])
        self.assertNotIn("Data quality", [r["kind"] for r in self.snapshot["recommendations"]])
