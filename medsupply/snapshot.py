"""Assemble the dashboard document: one JSON-ready description of the whole analysis."""

from __future__ import annotations

from datetime import date
from math import inf
from typing import Any

from .analysis import Line, analyse, classify, expiry_alerts
from .models import Network, PairKey, Status
from .planning import Order, Transfer, flows, plan_procurement, plan_transfers
from .policy import Policy
from .recommendations import Recommendation, build_recommendations

_RANK = {Status.CRITICAL: 0, Status.WARNING: 1, Status.HEALTHY: 2}


def build_snapshot(
    net: Network, policy: Policy | None = None, *, today: date | None = None
) -> dict[str, Any]:
    """Run the whole pipeline and return a JSON-serialisable dictionary.

    ``today`` is the date the snapshot is produced for. It only affects the data-age check,
    so a fixed value keeps the output fully deterministic.
    """
    policy = policy or Policy()
    today = today or date.today()
    names = {m.id: m.name for m in net.medicines}
    lines = analyse(net, policy)
    alerts = expiry_alerts(net, lines, policy)
    transfers = plan_transfers(net, lines, policy)
    orders = plan_procurement(net, lines, transfers, policy)
    recs = build_recommendations(net, lines, transfers, orders, alerts, policy, today)
    inbound, outbound = flows(transfers)
    at_risk = [line for line in lines.values() if line.status is not Status.HEALTHY]
    secured = sum(
        1
        for line in at_risk
        if inbound[(line.facility, line.medicine)] > 0
        and classify(_cover_after(line, inbound, outbound), policy) is Status.HEALTHY
    )
    inventory = sorted(
        lines.values(),
        key=lambda line: (_RANK[line.status], line.cover if line.cover is not None else inf),
    )
    return {
        "as_of": net.as_of.isoformat(),
        "policy": {
            "critical_days": policy.critical_days,
            "warning_days": policy.warning_days,
            "expiry_window_days": policy.expiry_window_days,
            "target_cover_days": policy.target_cover_days,
            "donor_reserve_days": policy.donor_reserve_days,
            "projection_days": policy.projection_days,
        },
        "summary": {
            "medicines": len(net.medicines),
            "facilities": len(net.facilities),
            "critical": sum(line.status is Status.CRITICAL for line in lines.values()),
            "warning": sum(line.status is Status.WARNING for line in lines.values()),
            "expiring_soon": sum(
                1 for a in alerts if 0 <= a.days_left <= policy.expiry_window_days
            ),
            "expired_batches": sum(1 for a in alerts if a.days_left < 0),
            "transfers": len(transfers),
            "orders": len(orders),
            "data_age_days": (today - net.as_of).days,
        },
        "inventory": [_inventory_item(line, names, policy) for line in inventory],
        "expiry": [
            {
                "facility": a.facility,
                "medicine": a.medicine,
                "medicine_name": names[a.medicine],
                "batch_id": a.batch_id,
                "units": a.units,
                "expiry": a.expiry.isoformat(),
                "days_left": a.days_left,
                "waste": a.waste,
                "action": a.action,
            }
            for a in alerts
        ],
        "transfers": [_transfer_item(t, names) for t in transfers],
        "procurement": [_order_item(o, names) for o in orders],
        "recommendations": [_recommendation_item(r) for r in recs],
        "impact": {
            "at_risk_lines": len(at_risk),
            "secured_by_transfer": secured,
            "units_redistributed": sum(t.units for t in transfers),
            "waste_avoided_units": sum(t.waste_avoided for t in transfers),
            "projected_waste_units": sum(line.waste for line in lines.values()),
            "units_to_order": sum(o.units for o in orders),
        },
    }


def _cover_after(line: Line, inbound: Any, outbound: Any) -> float | None:
    """Days of cover once the planned transfers have arrived and left."""
    pair: PairKey = (line.facility, line.medicine)
    stock = line.usable_units + inbound[pair] - outbound[pair]
    return line.forecast.days_until_depleted(stock) if line.rate > 1e-9 else None


def _inventory_item(line: Line, names: dict[str, str], policy: Policy) -> dict[str, Any]:
    return {
        "facility": line.facility,
        "medicine": line.medicine,
        "medicine_name": names[line.medicine],
        "usable_units": line.usable_units,
        "expired_units": line.expired_units,
        "rate": round(line.rate, 2),
        "trend_pct": round(line.trend_pct, 1),
        "cover": None if line.cover is None else round(line.cover, 1),
        "status": line.status.value,
        "stockout": _iso(line.stockout),
        "waste": line.waste,
        "earliest_expiry": _iso(line.earliest_expiry),
        "spare_units": line.spare_units,
        "projection": line.forecast.projection(line.usable_units, policy.projection_days),
    }


def _transfer_item(transfer: Transfer, names: dict[str, str]) -> dict[str, Any]:
    return {
        "id": transfer.id,
        "medicine": transfer.medicine,
        "medicine_name": names[transfer.medicine],
        "source": transfer.source,
        "target": transfer.target,
        "units": transfer.units,
        "distance_km": transfer.distance_km,
        "transit_days": transfer.transit_days,
        "arrival": transfer.arrival.isoformat(),
        "waste_avoided": transfer.waste_avoided,
        "reason": transfer.reason,
        "status": transfer.status.value,
    }


def _order_item(order: Order, names: dict[str, str]) -> dict[str, Any]:
    return {
        "facility": order.facility,
        "medicine": order.medicine,
        "medicine_name": names[order.medicine],
        "units": order.units,
        "order_by": order.order_by.isoformat(),
        "lead_time_days": order.lead_time_days,
        "urgency": order.urgency.value,
        "reason": order.reason,
    }


def _recommendation_item(rec: Recommendation) -> dict[str, Any]:
    return {
        "kind": rec.kind,
        "severity": rec.severity.value,
        "title": rec.title,
        "why": rec.why,
        "affected": rec.affected,
        "action": rec.action,
    }


def _iso(day: date | None) -> str | None:
    return None if day is None else day.isoformat()
