"""Redistribution and procurement planning under explicit feasibility constraints.

Transfers are proposals: the software never moves stock. Each transfer is created with a
``pending_approval`` status and must be authorised by a person.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum
from math import ceil, floor, inf, sqrt

from .analysis import Line, days_left
from .models import Network, PairKey, Status, Urgency
from .policy import Policy

RATE_EPSILON = 1e-9


class ApprovalStatus(str, Enum):
    """Lifecycle state of a proposed transfer."""

    PENDING_APPROVAL = "pending_approval"


@dataclass(frozen=True)
class Transfer:
    """A proposed movement of stock from a donor facility to a recipient facility."""

    id: str
    medicine: str
    source: str
    target: str
    units: int
    distance_km: float
    transit_days: int
    arrival: date
    waste_avoided: int
    reason: str
    status: ApprovalStatus = ApprovalStatus.PENDING_APPROVAL


@dataclass(frozen=True)
class Order:
    """A recommended purchase from the supplier for one facility and medicine."""

    facility: str
    medicine: str
    units: int
    order_by: date
    lead_time_days: int
    urgency: Urgency
    reason: str


@dataclass(frozen=True)
class _Donor:
    facility: str
    distance_km: float
    transit_days: int
    available: int


def flows(transfers: Sequence[Transfer]) -> tuple[Counter[PairKey], Counter[PairKey]]:
    """Units arriving at and leaving each (facility, medicine) pair under the plan."""
    inbound: Counter[PairKey] = Counter()
    outbound: Counter[PairKey] = Counter()
    for transfer in transfers:
        inbound[(transfer.target, transfer.medicine)] += transfer.units
        outbound[(transfer.source, transfer.medicine)] += transfer.units
    return inbound, outbound


def plan_transfers(net: Network, lines: dict[PairKey, Line], policy: Policy) -> list[Transfer]:
    """Match facilities that face shortages with donors that hold safe surplus.

    A donor keeps its reserve. The route must be within ``max_distance_km`` and the stock
    must arrive before the recipient runs out. Only batches with enough shelf life left on
    arrival are shipped, and each trip is capped at the vehicle capacity. Among feasible
    donors, those whose stock would otherwise expire are preferred, then the nearest.
    """
    names = {m.id: m.name for m in net.medicines}
    shipped: Counter[PairKey] = Counter()
    waste_left = {pair: line.waste for pair, line in lines.items()}
    recipients = sorted(
        (line for line in lines.values() if line.status is not Status.HEALTHY),
        key=lambda line: (_cover_key(line), line.facility, line.medicine),
    )
    transfers: list[Transfer] = []
    for recipient in recipients:
        need = _units_needed(recipient, policy)
        while need > 0:
            donor = _best_donor(net, recipient, lines, policy, shipped, waste_left)
            if donor is None:
                break
            pair = (donor.facility, recipient.medicine)
            take = min(need, donor.available, policy.vehicle_capacity_units)
            avoided = min(take, waste_left[pair])
            reason = _transfer_reason(
                names[recipient.medicine], recipient, lines[pair], take, avoided, policy
            )
            transfers.append(
                Transfer(
                    id=f"T{len(transfers) + 1:02d}",
                    medicine=recipient.medicine,
                    source=donor.facility,
                    target=recipient.facility,
                    units=take,
                    distance_km=donor.distance_km,
                    transit_days=donor.transit_days,
                    arrival=net.as_of + timedelta(days=donor.transit_days),
                    waste_avoided=avoided,
                    reason=reason,
                )
            )
            shipped[pair] += take
            waste_left[pair] -= avoided
            need -= take
    return transfers


def plan_procurement(
    net: Network, lines: dict[PairKey, Line], transfers: Sequence[Transfer], policy: Policy
) -> list[Order]:
    """Recommend purchases where stock after planned transfers is below the reorder point.

    The reorder point is the demand expected during the supplier lead time plus safety
    stock, ``z * sigma * sqrt(lead time)``, where sigma is the forecast error. An order
    restores cover for the lead time plus the target horizon, rounded up to whole packs.
    """
    inbound, outbound = flows(transfers)
    medicines = {m.id: m for m in net.medicines}
    orders: list[Order] = []
    for pair, line in lines.items():
        if line.forecast.rate <= RATE_EPSILON:
            continue
        medicine = medicines[pair[1]]
        lead = medicine.lead_time_days
        effective = line.usable_units + inbound[pair] - outbound[pair]
        safety = policy.service_level_z * line.forecast.residual_sd * sqrt(lead)
        reorder_point = line.forecast.demand_over(lead) + safety
        if effective > reorder_point:
            continue
        target = line.forecast.demand_over(lead + policy.target_cover_days) + safety
        packs = ceil(max(0.0, target - effective) / medicine.pack_size)
        if packs == 0:
            continue
        cover_after = line.forecast.days_until_depleted(effective)
        expedite = cover_after is not None and cover_after < lead
        order_by = net.as_of
        if cover_after is not None:
            order_by = net.as_of + timedelta(days=max(0, floor(cover_after) - lead))
        orders.append(
            Order(
                facility=pair[0],
                medicine=pair[1],
                units=packs * medicine.pack_size,
                order_by=order_by,
                lead_time_days=lead,
                urgency=Urgency.EXPEDITE if expedite else Urgency.ROUTINE,
                reason=_order_reason(effective, reorder_point, lead, cover_after, expedite),
            )
        )
    return sorted(
        orders,
        key=lambda o: (o.urgency is not Urgency.EXPEDITE, o.order_by, o.facility, o.medicine),
    )


def _cover_key(line: Line) -> float:
    return line.cover if line.cover is not None else inf


def _units_needed(recipient: Line, policy: Policy) -> int:
    """Units that bring the recipient up to the target cover from its usable stock."""
    target = recipient.forecast.demand_over(policy.target_cover_days)
    return max(0, ceil(target) - recipient.usable_units)


def _best_donor(
    net: Network,
    recipient: Line,
    lines: dict[PairKey, Line],
    policy: Policy,
    shipped: Counter[PairKey],
    waste_left: dict[PairKey, int],
) -> _Donor | None:
    """Return the best feasible donor for one recipient, or None if none can help in time."""
    cover = recipient.cover
    if cover is None:
        return None
    ranked: list[tuple[tuple[float, float, str], _Donor]] = []
    for facility in net.facility_ids:
        pair = (facility, recipient.medicine)
        km = net.distance(facility, recipient.facility)
        if facility == recipient.facility or km > policy.max_distance_km:
            continue
        donor = lines[pair]
        if donor.spare_units <= shipped[pair]:
            continue
        transit = max(1, ceil(km / policy.km_per_day))
        if transit >= cover:
            continue
        shippable = sum(
            b.units
            for b in net.batches_for(*pair)
            if days_left(b.expiry, net.as_of) >= transit + policy.min_shelf_days
        )
        available = min(donor.spare_units, shippable) - shipped[pair]
        if available > 0:
            rank = (-waste_left[pair], km, facility)
            ranked.append((rank, _Donor(facility, km, transit, available)))
    return min(ranked, key=lambda item: item[0])[1] if ranked else None


def _transfer_reason(
    name: str, recipient: Line, donor: Line, take: int, avoided: int, policy: Policy
) -> str:
    text = (
        f"Facility {recipient.facility} has {_days_text(recipient.cover)} of {name} left against "
        f"forecast demand of {recipient.rate:.1f} units/day. Facility {donor.facility} holds "
        f"{donor.usable_units} usable units and can spare {take} while keeping a "
        f"{policy.donor_reserve_days}-day reserve."
    )
    if avoided:
        text += f" Shipping them also avoids about {avoided} units expiring unused there."
    return text


def _order_reason(
    effective: int, reorder_point: float, lead: int, cover_after: float | None, expedite: bool
) -> str:
    text = (
        f"{effective} units remain after planned transfers, below the reorder point of "
        f"{reorder_point:.0f} units ({lead}-day lead time plus safety stock)."
    )
    if expedite and cover_after is not None:
        text += (
            f" Stock lasts {cover_after:.1f} days, less than a standard delivery; order urgently."
        )
    return text


def _days_text(cover: float | None) -> str:
    return "no demand" if cover is None else f"{cover:.1f} days"
