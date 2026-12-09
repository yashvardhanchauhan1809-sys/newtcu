"""Immutable domain model of a medicine supply network."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from math import inf

PairKey = tuple[str, str]
"""A (facility identifier, medicine identifier) pair."""


class Status(str, Enum):
    """Stockout risk level of one facility and medicine."""

    CRITICAL = "critical"
    WARNING = "warning"
    HEALTHY = "healthy"


class Urgency(str, Enum):
    """How soon a purchase order has to be placed."""

    EXPEDITE = "expedite"
    ROUTINE = "routine"


class Severity(str, Enum):
    """Priority of a recommendation."""

    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Facility:
    """A healthcare facility that holds and consumes medicines."""

    id: str
    name: str


@dataclass(frozen=True)
class Medicine:
    """A medicine, with its supplier lead time and the size of one order pack."""

    id: str
    name: str
    lead_time_days: int
    pack_size: int = 1

    def __post_init__(self) -> None:
        """Reject values that cannot describe a real supply network."""
        if self.lead_time_days < 0:
            raise ValueError(f"medicine {self.id}: lead time cannot be negative")
        if self.pack_size < 1:
            raise ValueError(f"medicine {self.id}: pack size must be at least 1")


@dataclass(frozen=True)
class Batch:
    """A batch of one medicine held at one facility."""

    facility: str
    medicine: str
    batch_id: str
    units: int
    expiry: date

    def __post_init__(self) -> None:
        """Reject values that cannot describe a real supply network."""
        if self.units < 0:
            raise ValueError(f"batch {self.batch_id}: units cannot be negative")


@dataclass(frozen=True)
class Network:
    """Facilities, stock, consumption history and distances on one reference date.

    ``usage`` holds, for every facility and medicine, the daily units consumed, oldest
    first. The last value is the day before ``as_of``.
    """

    as_of: date
    facilities: tuple[Facility, ...]
    medicines: tuple[Medicine, ...]
    batches: tuple[Batch, ...]
    usage: Mapping[PairKey, tuple[float, ...]]
    distances_km: Mapping[frozenset[str], float]
    _batches_by_pair: dict[PairKey, tuple[Batch, ...]] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        """Reject values that cannot describe a real supply network."""
        self._validate()
        grouped: dict[PairKey, list[Batch]] = {}
        for batch in self.batches:
            grouped.setdefault((batch.facility, batch.medicine), []).append(batch)
        ordered = {
            pair: tuple(sorted(items, key=lambda b: (b.expiry, b.batch_id)))
            for pair, items in grouped.items()
        }
        object.__setattr__(self, "_batches_by_pair", ordered)

    @property
    def facility_ids(self) -> tuple[str, ...]:
        """Facility identifiers in declaration order."""
        return tuple(f.id for f in self.facilities)

    def pairs(self) -> tuple[PairKey, ...]:
        """Every (facility, medicine) pair, facility-major."""
        return tuple((f, m.id) for f in self.facility_ids for m in self.medicines)

    def medicine(self, medicine_id: str) -> Medicine:
        """Return the medicine with this identifier."""
        for medicine in self.medicines:
            if medicine.id == medicine_id:
                return medicine
        raise KeyError(medicine_id)

    def batches_for(self, facility: str, medicine: str) -> tuple[Batch, ...]:
        """Batches of one medicine at one facility, earliest expiry first (FEFO order)."""
        return self._batches_by_pair.get((facility, medicine), ())

    def distance(self, a: str, b: str) -> float:
        """Road distance in kilometres, or infinity when no route is recorded."""
        if a == b:
            return 0.0
        return self.distances_km.get(frozenset((a, b)), inf)

    def _validate(self) -> None:
        facility_ids = [f.id for f in self.facilities]
        medicine_ids = [m.id for m in self.medicines]
        if not facility_ids or not medicine_ids:
            raise ValueError("at least one facility and one medicine are required")
        if len(set(facility_ids)) != len(facility_ids):
            raise ValueError("facility identifiers must be unique")
        if len(set(medicine_ids)) != len(medicine_ids):
            raise ValueError("medicine identifiers must be unique")
        facilities, medicines = set(facility_ids), set(medicine_ids)
        for batch in self.batches:
            if batch.facility not in facilities or batch.medicine not in medicines:
                raise ValueError(
                    f"batch {batch.batch_id} refers to an unknown facility or medicine"
                )
        for pair in self.pairs():
            series = self.usage.get(pair)
            if series is None:
                raise ValueError(
                    f"no consumption history for facility {pair[0]}, medicine {pair[1]}"
                )
            if len(series) < 2:
                raise ValueError(
                    f"facility {pair[0]}, medicine {pair[1]}: need two days of history"
                )
            if min(series) < 0:
                raise ValueError(f"facility {pair[0]}, medicine {pair[1]}: negative consumption")
        unknown = set(self.usage) - set(self.pairs())
        if unknown:
            raise ValueError(f"consumption recorded for unknown pair {sorted(unknown)[0]}")
        for route, km in self.distances_km.items():
            if len(route) != 2 or not route <= facilities:
                raise ValueError("distances must join two known, different facilities")
            if km < 0:
                raise ValueError("distances cannot be negative")
