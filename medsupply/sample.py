"""Deterministic simulated dataset for demonstrations and tests.

The scenario reproduces the example in the problem statement: Facility A holds 5 units of
Medicine X and runs out in about four days, while Facility B holds 100 units, part of which
will expire unused. Run ``medsupply sample DIR`` to regenerate the bundled CSV files.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Final

from .models import Batch, Facility, Medicine, Network, PairKey

SEED: Final = 2026
HISTORY_DAYS: Final = 28
AS_OF: Final = date(2026, 12, 9)
FACILITY_IDS: Final = ("A", "B", "C")
DISTANCES_KM: Final = {("A", "B"): 40.0, ("A", "C"): 95.0, ("B", "C"): 70.0}
MEDICINES: Final = (
    ("X", "Medicine X", 3, 1),
    ("Y", "Medicine Y", 3, 1),
    ("Z", "Medicine Z", 5, 1),
    ("P", "Paracetamol 500 mg", 2, 10),
    ("I", "Insulin (regular)", 7, 1),
    ("S", "Salbutamol inhaler", 4, 1),
)
# medicine -> one entry per facility A, B, C: (base demand per day, daily growth,
# batches as (units, shelf life in days from AS_OF)).
SCENARIO: Final = {
    "X": (
        (1.2, 0.02, ((5, 60),)),
        (1.5, 0.0, ((100, 40),)),
        (0.6, 0.0, ((20, 80),)),
    ),
    "Y": (
        (2.0, 0.0, ((30, 20), (50, 120))),
        (0.8, 0.01, ((10, 90),)),
        (0.9, 0.0, ((15, 25),)),
    ),
    "Z": (
        (1.6, 0.0, ((20, 70),)),
        (0.9, 0.0, ((15, 50),)),
        (1.0, 0.0, ((120, 28),)),
    ),
    "P": (
        (30.0, 0.0, ((600, 300),)),
        (22.0, 0.0, ((500, 300),)),
        (12.0, 0.0, ((100, 280),)),
    ),
    "I": (
        (2.0, 0.0, ((18, 40),)),
        (1.5, 0.0, ((19, 35),)),
        (1.1, 0.0, ((7, 60),)),
    ),
    "S": (
        (1.0, 0.0, ((50, 200),)),
        (1.2, 0.0, ((60, 200),)),
        (1.1, 0.0, ((55, 200),)),
    ),
}


def generate(seed: int = SEED) -> Network:
    """Build the simulated network. The same seed always gives the same data."""
    rng = random.Random(seed)
    batches: list[Batch] = []
    usage: dict[PairKey, tuple[float, ...]] = {}
    for medicine_id, _name, _lead, _pack in MEDICINES:
        for facility, (base, growth, stock) in zip(
            FACILITY_IDS, SCENARIO[medicine_id], strict=True
        ):
            for number, (units, shelf) in enumerate(stock, start=1):
                batch_id = f"{facility}{medicine_id}-{number}"
                batches.append(
                    Batch(facility, medicine_id, batch_id, units, AS_OF + timedelta(days=shelf))
                )
            usage[(facility, medicine_id)] = tuple(
                round(
                    max(
                        0.0,
                        base * (1 + growth * (t - (HISTORY_DAYS - 1))) + rng.gauss(0, 0.1 * base),
                    ),
                    2,
                )
                for t in range(HISTORY_DAYS)
            )
    return Network(
        as_of=AS_OF,
        facilities=tuple(Facility(f, f"Facility {f}") for f in FACILITY_IDS),
        medicines=tuple(Medicine(i, name, lead, pack) for i, name, lead, pack in MEDICINES),
        batches=tuple(batches),
        usage=usage,
        distances_km={frozenset(pair): km for pair, km in DISTANCES_KM.items()},
    )


def write_csv(network: Network, out_dir: Path) -> list[Path]:
    """Write a network as the five CSV files read by :func:`medsupply.loader.load_network`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tables: dict[str, tuple[tuple[str, ...], list[tuple[str, ...]]]] = {
        "facilities.csv": (
            ("facility_id", "name"),
            [(f.id, f.name) for f in network.facilities],
        ),
        "medicines.csv": (
            ("medicine_id", "name", "lead_time_days", "pack_size"),
            [(m.id, m.name, str(m.lead_time_days), str(m.pack_size)) for m in network.medicines],
        ),
        "stock_batches.csv": (
            ("facility_id", "medicine_id", "batch_id", "units", "expiry_date"),
            [
                (b.facility, b.medicine, b.batch_id, str(b.units), b.expiry.isoformat())
                for b in network.batches
            ],
        ),
        "consumption.csv": (("facility_id", "medicine_id", "date", "units"), _consumption(network)),
        "distances.csv": (("facility_a", "facility_b", "km"), _distances(network)),
    }
    written: list[Path] = []
    for filename, (header, rows) in tables.items():
        path = out_dir / filename
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle, lineterminator="\n")
            writer.writerow(header)
            writer.writerows(rows)
        written.append(path)
    return written


def _consumption(network: Network) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    for pair in network.pairs():
        series = network.usage[pair]
        for index, units in enumerate(series):
            day = network.as_of - timedelta(days=len(series) - index)
            rows.append((pair[0], pair[1], day.isoformat(), f"{units:.2f}"))
    return rows


def _distances(network: Network) -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    for route in sorted(network.distances_km, key=sorted):
        a, b = sorted(route)
        rows.append((a, b, f"{network.distances_km[route]:.1f}"))
    return rows
