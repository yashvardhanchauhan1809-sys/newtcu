"""Load a supply network from CSV files and report every problem with its file and line."""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from itertools import pairwise
from math import isfinite
from pathlib import Path
from typing import Final

from .models import Batch, Facility, Medicine, Network, PairKey

MAX_SHELF_LIFE_DAYS: Final = 3650

COLUMNS: Final[dict[str, tuple[str, ...]]] = {
    "facilities.csv": ("facility_id", "name"),
    "medicines.csv": ("medicine_id", "name", "lead_time_days", "pack_size"),
    "stock_batches.csv": ("facility_id", "medicine_id", "batch_id", "units", "expiry_date"),
    "consumption.csv": ("facility_id", "medicine_id", "date", "units"),
    "distances.csv": ("facility_a", "facility_b", "km"),
}

Row = tuple[int, dict[str, str]]  # (line number in the file, column name -> value)


class DataError(ValueError):
    """An input file is missing, malformed or internally inconsistent."""


def load_network(data_dir: Path | str, as_of: date | None = None) -> Network:
    """Read the five CSV files in ``data_dir`` and return a validated :class:`Network`.

    Consumption must be recorded up to the day before ``as_of``. When ``as_of`` is omitted
    it is the day after the newest consumption record, so the analysis uses the latest data.
    """
    root = Path(data_dir)
    tables = {name: _read(root / name, columns) for name, columns in COLUMNS.items()}
    facilities = _parse_facilities(tables["facilities.csv"])
    medicines = _parse_medicines(tables["medicines.csv"])
    facility_ids = {f.id for f in facilities}
    medicine_ids = {m.id for m in medicines}
    usage, last_day = _parse_usage(tables["consumption.csv"], facility_ids, medicine_ids)
    reference = as_of or last_day + timedelta(days=1)
    if last_day != reference - timedelta(days=1):
        raise DataError(
            f"consumption.csv: records must end on {reference - timedelta(days=1)}, "
            f"but the newest record is {last_day}"
        )
    batches = _parse_batches(tables["stock_batches.csv"], facility_ids, medicine_ids, reference)
    distances = _parse_distances(tables["distances.csv"], facility_ids)
    try:
        return Network(
            as_of=reference,
            facilities=facilities,
            medicines=medicines,
            batches=batches,
            usage=usage,
            distances_km=distances,
        )
    except ValueError as exc:
        raise DataError(str(exc)) from exc


def _read(path: Path, columns: tuple[str, ...]) -> list[Row]:
    if not path.is_file():
        raise DataError(f"missing file {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        present = set(reader.fieldnames or ())
        missing = [column for column in columns if column not in present]
        if missing:
            raise DataError(f"{path.name}: missing column(s) {', '.join(missing)}")
        return [
            (reader.line_num, {k: (v or "").strip() for k, v in row.items() if k is not None})
            for row in reader
        ]


def _parse_facilities(rows: Iterable[Row]) -> tuple[Facility, ...]:
    seen: set[str] = set()
    facilities: list[Facility] = []
    for line, row in rows:
        where = _where("facilities.csv", line)
        facility_id = _text(row, "facility_id", where)
        if facility_id in seen:
            raise DataError(f"{where}: duplicate facility_id {facility_id!r}")
        seen.add(facility_id)
        facilities.append(Facility(facility_id, _text(row, "name", where)))
    return tuple(facilities)


def _parse_medicines(rows: Iterable[Row]) -> tuple[Medicine, ...]:
    seen: set[str] = set()
    medicines: list[Medicine] = []
    for line, row in rows:
        where = _where("medicines.csv", line)
        medicine_id = _text(row, "medicine_id", where)
        if medicine_id in seen:
            raise DataError(f"{where}: duplicate medicine_id {medicine_id!r}")
        seen.add(medicine_id)
        medicines.append(
            Medicine(
                id=medicine_id,
                name=_text(row, "name", where),
                lead_time_days=_int(row, "lead_time_days", where, minimum=0),
                pack_size=_int(row, "pack_size", where, minimum=1),
            )
        )
    return tuple(medicines)


def _parse_usage(
    rows: Iterable[Row], facility_ids: set[str], medicine_ids: set[str]
) -> tuple[dict[PairKey, tuple[float, ...]], date]:
    grouped: dict[PairKey, list[tuple[date, float, int]]] = defaultdict(list)
    newest: date | None = None
    for line, row in rows:
        where = _where("consumption.csv", line)
        pair = (
            _known(row, "facility_id", facility_ids, where, "facility"),
            _known(row, "medicine_id", medicine_ids, where, "medicine"),
        )
        day = _date(row, "date", where)
        grouped[pair].append((day, _float(row, "units", where, minimum=0.0), line))
        newest = day if newest is None or day > newest else newest
    if newest is None:
        raise DataError("consumption.csv: no consumption records")
    usage: dict[PairKey, tuple[float, ...]] = {}
    for facility in sorted(facility_ids):
        for medicine in sorted(medicine_ids):
            pair = (facility, medicine)
            entries = sorted(grouped.get(pair, []))
            if not entries:
                raise DataError(
                    f"consumption.csv: no records for facility {facility}, medicine {medicine}"
                )
            for (previous, _, _), (day, _, line) in pairwise(entries):
                if day != previous + timedelta(days=1):
                    raise DataError(
                        f"consumption.csv, line {line}: {facility}/{medicine} has a gap or "
                        f"duplicate after {previous}"
                    )
            usage[pair] = tuple(units for _, units, _ in entries)
    return usage, newest


def _parse_batches(
    rows: Iterable[Row], facility_ids: set[str], medicine_ids: set[str], as_of: date
) -> tuple[Batch, ...]:
    seen: set[tuple[str, str, str]] = set()
    batches: list[Batch] = []
    for line, row in rows:
        where = _where("stock_batches.csv", line)
        facility = _known(row, "facility_id", facility_ids, where, "facility")
        medicine = _known(row, "medicine_id", medicine_ids, where, "medicine")
        batch_id = _text(row, "batch_id", where)
        if (facility, medicine, batch_id) in seen:
            raise DataError(f"{where}: duplicate batch {batch_id!r} for {facility}/{medicine}")
        seen.add((facility, medicine, batch_id))
        expiry = _date(row, "expiry_date", where)
        if (expiry - as_of).days > MAX_SHELF_LIFE_DAYS:
            raise DataError(f"{where}: expiry is more than ten years away")
        batches.append(
            Batch(facility, medicine, batch_id, _int(row, "units", where, minimum=0), expiry)
        )
    return tuple(batches)


def _parse_distances(rows: Iterable[Row], facility_ids: set[str]) -> dict[frozenset[str], float]:
    distances: dict[frozenset[str], float] = {}
    for line, row in rows:
        where = _where("distances.csv", line)
        a = _known(row, "facility_a", facility_ids, where, "facility")
        b = _known(row, "facility_b", facility_ids, where, "facility")
        if a == b:
            raise DataError(f"{where}: a facility cannot be a distance from itself")
        route = frozenset((a, b))
        if route in distances:
            raise DataError(f"{where}: duplicate distance between {a} and {b}")
        distances[route] = _float(row, "km", where, minimum=0.0)
    return distances


def _where(name: str, line: int) -> str:
    return f"{name}, line {line}"


def _text(row: dict[str, str], key: str, where: str) -> str:
    value = row.get(key, "")
    if not value:
        raise DataError(f"{where}: '{key}' is empty")
    return value


def _known(row: dict[str, str], key: str, known: set[str], where: str, label: str) -> str:
    value = _text(row, key, where)
    if value not in known:
        raise DataError(f"{where}: unknown {label} {value!r}")
    return value


def _int(row: dict[str, str], key: str, where: str, *, minimum: int) -> int:
    raw = _text(row, key, where)
    try:
        value = int(raw)
    except ValueError:
        raise DataError(f"{where}: '{key}' must be a whole number, got {raw!r}") from None
    if value < minimum:
        raise DataError(f"{where}: '{key}' must be at least {minimum}")
    return value


def _float(row: dict[str, str], key: str, where: str, *, minimum: float) -> float:
    raw = _text(row, key, where)
    try:
        value = float(raw)
    except ValueError:
        raise DataError(f"{where}: '{key}' must be a number, got {raw!r}") from None
    if not isfinite(value) or value < minimum:
        raise DataError(f"{where}: '{key}' must be a finite number of at least {minimum}")
    return value


def _date(row: dict[str, str], key: str, where: str) -> date:
    raw = _text(row, key, where)
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise DataError(
            f"{where}: '{key}' must be a date such as 2026-12-31, got {raw!r}"
        ) from None
