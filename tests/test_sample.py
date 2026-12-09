import tempfile
import unittest
from pathlib import Path

from medsupply.paths import SAMPLE_DATA_DIR
from medsupply.sample import generate, write_csv


class SampleDataTests(unittest.TestCase):
    def test_committed_csv_files_match_the_generator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for path in write_csv(generate(), Path(tmp)):
                self.assertEqual(
                    path.read_bytes(), (SAMPLE_DATA_DIR / path.name).read_bytes(), path.name
                )

    def test_generator_is_deterministic(self) -> None:
        self.assertEqual(generate(), generate())
