"""Plain-language recommendations: why a risk exists, who is affected and what to do."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from .analysis import ExpiryAlert, Line
from .models import Network, PairKey, Severity, Status, Urgency
from .planning import Order, Transfer
from .policy import Policy


@dataclass(frozen=True)
class Recommendation:
    """One prioritised, explained action for the people running the network."""

    kind: str
    severity: Severity
    title: str
    why: str
    affected: str
    action: str


def build_recommendations(
    net: Network,
    lines: dict[PairKey, Line],
    transfers: Sequence[Transfer],
    orders: Sequence[Order],
    alerts: Sequence[ExpiryAlert],
    policy: Policy,
    today: date,
) -> list[Recommendation]:
    """Return recommendations in priority order: data quality, shortages, orders, waste."""
    names = {m.id: m.name for m in net.medicines}
    recs: list[Recommendation] = []
    age = (today - net.as_of).days
    if age > policy.max_data_age_days:
        recs.append(
            Recommendation(
                kind="Data quality",
                severity=Severity.WARNING,
                title=f"Stock records are {age} days old",
                why=(
                    f"Recommendations use stock as of {_long(net.as_of)}, so stock may have "
                    "changed since then."
                ),
                affected="All facilities",
                action="Verify stock counts before approving any transfer or order.",
            )
        )
    shortages = sorted(
        (pair for pair, line in lines.items() if line.status is not Status.HEALTHY),
        key=lambda pair: (_cover_or_zero(lines[pair]), pair),
    )
    for pair in shortages:
        line = lines[pair]
        recs.append(_shortage(net, line, transfers, orders, names[line.medicine], policy))
    for order in orders:
        if lines[(order.facility, order.medicine)].status is Status.HEALTHY:
            recs.append(_procurement(order, names[order.medicine]))
    recs.extend(_waste(alert, transfers, names[alert.medicine]) for alert in alerts if alert.waste)
    return recs


def _cover_or_zero(line: Line) -> float:
    return line.cover if line.cover is not None else 0.0


def _shortage(
    net: Network,
    line: Line,
    transfers: Sequence[Transfer],
    orders: Sequence[Order],
    name: str,
    policy: Policy,
) -> Recommendation:
    pair = (line.facility, line.medicine)
    lead = net.medicine(line.medicine).lead_time_days
    cover = _cover_or_zero(line)
    why = [
        f"Facility {line.facility} holds {line.usable_units} usable units of {name}: about "
        f"{cover:.1f} days of cover at a forecast demand of {line.rate:.1f} units/day."
    ]
    if line.trend_pct >= policy.trend_alert_pct:
        why.append(f"Demand is rising {line.trend_pct:.1f}% per day.")
    if line.stockout is not None:
        if cover < lead:
            why.append(
                f"Stock runs out on {_long(line.stockout)}, before a standard {lead}-day "
                "supplier delivery could arrive."
            )
        else:
            why.append(f"Stock runs out on {_long(line.stockout)} unless replenished.")
    inbound = [t for t in transfers if (t.target, t.medicine) == pair]
    actions = [
        f"Approve transfer {t.id}: move {t.units} units from Facility {t.source}, "
        f"arriving {_long(t.arrival)}."
        for t in inbound
    ]
    for order in orders:
        if (order.facility, order.medicine) == pair:
            article = "an urgent" if order.urgency is Urgency.EXPEDITE else "an"
            actions.append(
                f"Place {article} order for {order.units} units by {_long(order.order_by)}."
            )
    if not actions:
        actions.append("No donor can deliver in time: escalate for emergency procurement.")
    affected = f"Facility {line.facility}"
    donors = sorted({t.source for t in inbound})
    if donors:
        affected += "; supplied by " + ", ".join(f"Facility {d}" for d in donors)
    critical = line.status is Status.CRITICAL
    return Recommendation(
        kind="Prevent stockout" if critical else "Stock warning",
        severity=Severity.CRITICAL if critical else Severity.WARNING,
        title=f"{name} at Facility {line.facility}: {cover:.1f} days of cover",
        why=" ".join(why),
        affected=affected,
        action=" ".join(actions),
    )


def _procurement(order: Order, name: str) -> Recommendation:
    expedite = order.urgency is Urgency.EXPEDITE
    return Recommendation(
        kind="Procurement",
        severity=Severity.WARNING if expedite else Severity.INFO,
        title=(
            f"{'Urgent' if expedite else 'Routine'} order: {order.units} units of {name} "
            f"for Facility {order.facility}"
        ),
        why=order.reason,
        affected=f"Facility {order.facility}",
        action=f"Place the order by {_long(order.order_by)}.",
    )


def _waste(alert: ExpiryAlert, transfers: Sequence[Transfer], name: str) -> Recommendation:
    if alert.days_left < 0:
        return Recommendation(
            kind="Expired stock",
            severity=Severity.WARNING,
            title=f"{alert.units} units of {name} expired at Facility {alert.facility}",
            why=(
                f"Batch {alert.batch_id} expired on {_long(alert.expiry)}. "
                "Expired stock must not be dispensed."
            ),
            affected=f"Facility {alert.facility}",
            action=alert.action,
        )
    covering = [
        t.id
        for t in transfers
        if t.source == alert.facility and t.medicine == alert.medicine and t.waste_avoided
    ]
    action = alert.action
    if covering:
        action = (
            f"Partly covered by transfer {', '.join(covering)}. Dispense the rest first (FEFO)."
        )
    return Recommendation(
        kind="Reduce waste",
        severity=Severity.WARNING,
        title=f"{alert.waste} units of {name} at Facility {alert.facility} may expire unused",
        why=(
            f"Batch {alert.batch_id} ({alert.units} units) expires on {_long(alert.expiry)}, "
            f"in {alert.days_left} days; forecast demand will not use {alert.waste} of them."
        ),
        affected=f"Facility {alert.facility}",
        action=action,
    )


def _long(day: date) -> str:
    return f"{day.day} {day:%b %Y}"
