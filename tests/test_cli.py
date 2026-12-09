import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from medsupply import cli
from medsupply.paths import SAMPLE_DATA_DIR


def run(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_snapshot_prints_the_analysis_as_json(self) -> None:
        code, out, _ = run(
            ["snapshot", "--data-dir", str(SAMPLE_DATA_DIR), "--as-of", "2026-12-09"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["as_of"], "2026-12-09")

    def test_pretty_snapshot_is_indented(self) -> None:
        _, out, _ = run(["snapshot", "--data-dir", str(SAMPLE_DATA_DIR), "--pretty"])
        self.assertIn("\n  ", out)

    def test_sample_writes_the_five_csv_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run(["sample", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "consumption.csv").is_file())

    def test_data_errors_exit_with_code_two(self) -> None:
        code, _, err = run(["snapshot", "--data-dir", "/no/such/folder"])
        self.assertEqual(code, 2)
        self.assertIn("medsupply: error", err)

    def test_invalid_date_is_an_argument_error(self) -> None:
        with self.assertRaises(SystemExit):
            run(["snapshot", "--as-of", "yesterday"])

    def test_version_flag_exits_cleanly(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            run(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_running_without_a_command_starts_the_server(self) -> None:
        with mock.patch.object(cli.DashboardServer, "serve_forever", side_effect=KeyboardInterrupt):
            code, out, _ = run(["--port", "0"])
        self.assertEqual(code, 0)
        self.assertIn("MedSupply dashboard", out)

    def test_serving_on_a_network_address_prints_a_warning(self) -> None:
        with mock.patch.object(cli.DashboardServer, "serve_forever", side_effect=KeyboardInterrupt):
            _, _, err = run(["serve", "--host", "0.0.0.0", "--port", "0"])
        self.assertIn("reachable from other machines", err)
