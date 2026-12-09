"""Small, explicit networks used by the tests."""

from __future__ import annotations

from datetime import date, timedelta

from medsupply.models import Batch, Facility, Medicine, Network

AS_OF = date(2026, 1, 1)


def make_network(
    *,
    stock_a: int = 5,
    stock_b: int = 200,
    shelf_b: int = 100,
    rate_a: float = 1.0,
    rate_b: float = 1.0,
    km: float = 40.0,
    lead: int = 3,
    pack: int = 1,
) -> Network:
    """Two facilities (A and B) holding one medicine (M), with 14 days of flat consumption."""
    return Network(
        as_of=AS_OF,
        facilities=(Facility("A", "Facility A"), Facility("B", "Facility B")),
        medicines=(Medicine("M", "Medicine M", lead, pack),),
        batches=(
            Batch("A", "M", "A1", stock_a, AS_OF + timedelta(days=200)),
            Batch("B", "M", "B1", stock_b, AS_OF + timedelta(days=shelf_b)),
        ),
        usage={("A", "M"): (rate_a,) * 14, ("B", "M"): (rate_b,) * 14},
        distances_km={frozenset(("A", "B")): km},
    )
