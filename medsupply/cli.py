"""Command-line interface: ``serve`` (the default), ``snapshot`` and ``sample``."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Final

from . import __version__
from .loader import DataError, load_network
from .paths import SAMPLE_DATA_DIR, STATIC_DIR
from .sample import generate, write_csv
from .server import LOCAL_BIND_ADDRESSES, DashboardServer, load_assets
from .snapshot import build_snapshot

COMMANDS: Final = ("serve", "snapshot", "sample")
EXIT_OK: Final = 0
EXIT_DATA_ERROR: Final = 2


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for every sub-command."""
    parser = argparse.ArgumentParser(
        prog="medsupply",
        description="Predict medicine shortages, flag expiry waste and plan safe redistribution.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    serve = commands.add_parser("serve", help="run the dashboard on a local web server (default)")
    _add_data_options(serve)
    serve.add_argument(
        "--host", default="127.0.0.1", help="address to listen on (default: this machine)"
    )
    serve.add_argument("--port", type=int, default=8000, help="port to listen on (default: 8000)")
    serve.add_argument(
        "--allow-host",
        action="append",
        default=[],
        metavar="NAME",
        help="extra Host header name to accept, such as this machine's LAN name (repeatable)",
    )
    serve.set_defaults(handler=_serve)

    snapshot = commands.add_parser("snapshot", help="print the full analysis as JSON")
    _add_data_options(snapshot)
    snapshot.add_argument("--pretty", action="store_true", help="indent the JSON output")
    snapshot.set_defaults(handler=_snapshot)

    sample = commands.add_parser("sample", help="write the simulated dataset as CSV files")
    sample.add_argument("out_dir", type=Path, help="folder to write the five CSV files into")
    sample.set_defaults(handler=_sample)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command-line tool and return a process exit code."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in (*COMMANDS, "-h", "--help", "--version"):
        args.insert(0, "serve")
    namespace = build_parser().parse_args(args)
    try:
        return int(namespace.handler(namespace))
    except DataError as exc:
        print(f"medsupply: error: {exc}", file=sys.stderr)
        return EXIT_DATA_ERROR


def _add_data_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=SAMPLE_DATA_DIR,
        help="folder with the five input CSV files (default: bundled simulated data)",
    )
    parser.add_argument(
        "--as-of",
        type=_parse_date,
        default=None,
        metavar="YYYY-MM-DD",
        help="analysis date (default: the day after the newest consumption record)",
    )


def _parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a date like 2026-12-31, got {text!r}") from None


def _serve(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    network = load_network(args.data_dir, args.as_of)
    payload = json.dumps(build_snapshot(network, today=date.today())).encode("utf-8")
    server = DashboardServer(
        (args.host, args.port),
        payload=payload,
        assets=load_assets(STATIC_DIR),
        allowed_hosts=args.allow_host,
    )
    print(
        f"MedSupply dashboard: http://{args.host}:{server.server_port}  "
        f"(data as of {network.as_of.isoformat()}; Ctrl+C to stop)"
    )
    if args.host not in LOCAL_BIND_ADDRESSES:
        print(
            "warning: the dashboard is reachable from other machines and has no login",
            file=sys.stderr,
        )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return EXIT_OK


def _snapshot(args: argparse.Namespace) -> int:
    network = load_network(args.data_dir, args.as_of)
    document = build_snapshot(network, today=date.today())
    print(json.dumps(document, indent=2 if args.pretty else None, ensure_ascii=False))
    return EXIT_OK


def _sample(args: argparse.Namespace) -> int:
    for path in write_csv(generate(), args.out_dir):
        print(path)
    return EXIT_OK
