import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from medsupply.loader import DataError, load_network
from medsupply.paths import SAMPLE_DATA_DIR
from medsupply.sample import generate


class LoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "data"
        shutil.copytree(SAMPLE_DATA_DIR, self.root)

    def replace_text(self, name: str, old: str, new: str) -> None:
        path = self.root / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def drop_line(self, name: str, prefix: str) -> None:
        path = self.root / name
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if not line.startswith(prefix)]
        self.assertLess(len(kept), len(lines))
        path.write_text("".join(kept), encoding="utf-8")

    def test_bundled_sample_loads_and_matches_the_generator(self) -> None:
        self.assertEqual(load_network(SAMPLE_DATA_DIR), generate())

    def test_missing_file_is_reported(self) -> None:
        (self.root / "distances.csv").unlink()
        with self.assertRaisesRegex(DataError, "missing file"):
            load_network(self.root)

    def test_missing_column_is_reported(self) -> None:
        self.replace_text("medicines.csv", "pack_size", "pack")
        with self.assertRaisesRegex(DataError, "missing column"):
            load_network(self.root)

    def test_bad_number_names_the_file_and_line(self) -> None:
        self.replace_text("stock_batches.csv", "AX-1,5,", "AX-1,five,")
        with self.assertRaisesRegex(DataError, r"stock_batches\.csv, line 2.*whole number"):
            load_network(self.root)

    def test_negative_units_are_rejected(self) -> None:
        self.replace_text("stock_batches.csv", "AX-1,5,", "AX-1,-5,")
        with self.assertRaisesRegex(DataError, "at least 0"):
            load_network(self.root)

    def test_bad_date_is_rejected(self) -> None:
        self.replace_text("stock_batches.csv", "AX-1,5,2027-02-07", "AX-1,5,07/02/2027")
        with self.assertRaisesRegex(DataError, "must be a date"):
            load_network(self.root)

    def test_unknown_facility_is_rejected(self) -> None:
        self.replace_text("stock_batches.csv", "A,X,AX-1,5", "Q,X,AX-1,5")
        with self.assertRaisesRegex(DataError, "unknown facility 'Q'"):
            load_network(self.root)

    def test_duplicate_facility_is_rejected(self) -> None:
        with (self.root / "facilities.csv").open("a", encoding="utf-8") as handle:
            handle.write("A,Again\n")
        with self.assertRaisesRegex(DataError, "duplicate facility_id 'A'"):
            load_network(self.root)

    def test_gap_in_consumption_history_is_rejected(self) -> None:
        self.drop_line("consumption.csv", "A,X,2026-11-16,")
        with self.assertRaisesRegex(DataError, "gap or duplicate"):
            load_network(self.root)

    def test_missing_consumption_for_a_pair_is_rejected(self) -> None:
        self.drop_line("consumption.csv", "C,S,")
        with self.assertRaisesRegex(DataError, "no records for facility C, medicine S"):
            load_network(self.root)

    def test_history_must_end_the_day_before_the_analysis_date(self) -> None:
        with self.assertRaisesRegex(DataError, "must end on 2026-12-11"):
            load_network(self.root, as_of=date(2026, 12, 12))

    def test_missing_distances_are_allowed(self) -> None:
        (self.root / "distances.csv").write_text("facility_a,facility_b,km\n", encoding="utf-8")
        self.assertEqual(load_network(self.root).distances_km, {})
