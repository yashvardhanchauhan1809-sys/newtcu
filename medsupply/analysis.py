"""Per-line analysis: demand, usable stock, days of cover, risk status and expiry waste."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil

from .forecast import Forecast, fit_holt
from .models import Batch, Network, PairKey, Status
from .policy import Policy

RATE_EPSILON = 1e-9


@dataclass(frozen=True)
class Line:
    """Risk analysis of one medicine at one facility."""

    facility: str
    medicine: str
    usable_units: int  # stock that has not expired
    expired_units: int
    forecast: Forecast
    cover: float | None  # days until usable stock runs out; None when there is no demand
    status: Status
    stockout: date | None
    waste: int  # units that forecast demand cannot use before they expire
    earliest_expiry: date | None
    spare_units: int  # usable units above the donor reserve; zero unless healthy

    @property
    def rate(self) -> float:
        """Forecast demand for the next day, in units per day."""
        return self.forecast.rate

    @property
    def trend_pct(self) -> float:
        """Demand trend per day, as a percentage of the current level."""
        if self.forecast.level <= 0:
            return 0.0
        return 100.0 * self.forecast.trend / self.forecast.level


@dataclass(frozen=True)
class ExpiryAlert:
    """A batch that has expired, expires soon, or will be partly wasted."""

    facility: str
    medicine: str
    batch_id: str
    units: int
    expiry: date
    days_left: int
    waste: int
    action: str


def days_left(expiry: date, as_of: date) -> int:
    """Whole days from ``as_of`` until ``expiry``; negative once expired."""
    return (expiry - as_of).days


def classify(cover: float | None, policy: Policy) -> Status:
    """Map days of cover to a risk status. No predicted demand means healthy."""
    if cover is None or cover > policy.warning_days:
        return Status.HEALTHY
    return Status.CRITICAL if cover <= policy.critical_days else Status.WARNING


def batch_waste(batches: Sequence[Batch], forecast: Forecast, as_of: date) -> list[int]:
    """Units per batch that forecast demand cannot consume before the batch expires.

    Batches must be in first-expiry-first-out order. Demand is applied to the earliest
    expiring batch first, and whatever is left when a batch expires is waste.
    """
    consumed = 0.0
    wasted: list[int] = []
    for batch in batches:
        capacity = forecast.demand_over(days_left(batch.expiry, as_of)) - consumed
        used = min(float(batch.units), max(0.0, capacity))
        consumed += used
        wasted.append(round(batch.units - used))
    return wasted


def analyse(net: Network, policy: Policy) -> dict[PairKey, Line]:
    """Forecast demand and assess the risk of every facility and medicine pair."""
    lines: dict[PairKey, Line] = {}
    for pair in net.pairs():
        batches = net.batches_for(*pair)
        forecast = fit_holt(net.usage[pair])
        usable = sum(b.units for b in batches if days_left(b.expiry, net.as_of) >= 0)
        expired = sum(b.units for b in batches if days_left(b.expiry, net.as_of) < 0)
        cover = forecast.days_until_depleted(usable) if forecast.rate > RATE_EPSILON else None
        status = classify(cover, policy)
        spare = 0
        if status is Status.HEALTHY:
            reserve = ceil(forecast.demand_over(policy.donor_reserve_days))
            spare = max(0, usable - reserve)
        stocked = [b.expiry for b in batches if b.units > 0]
        lines[pair] = Line(
            facility=pair[0],
            medicine=pair[1],
            usable_units=usable,
            expired_units=expired,
            forecast=forecast,
            cover=None if cover is None else round(cover, 1),
            status=status,
            stockout=None if cover is None else net.as_of + timedelta(days=int(cover)),
            waste=sum(batch_waste(batches, forecast, net.as_of)),
            earliest_expiry=min(stocked) if stocked else None,
            spare_units=spare,
        )
    return lines


def expiry_alerts(net: Network, lines: dict[PairKey, Line], policy: Policy) -> list[ExpiryAlert]:
    """Flag batches that have expired, expire within the window, or will be partly wasted."""
    alerts: list[ExpiryAlert] = []
    for pair in net.pairs():
        batches = net.batches_for(*pair)
        wasted = batch_waste(batches, lines[pair].forecast, net.as_of)
        for batch, waste in zip(batches, wasted, strict=True):
            left = days_left(batch.expiry, net.as_of)
            if batch.units == 0 or (left > policy.expiry_window_days and waste == 0):
                continue
            alerts.append(
                ExpiryAlert(
                    facility=pair[0],
                    medicine=pair[1],
                    batch_id=batch.batch_id,
                    units=batch.units,
                    expiry=batch.expiry,
                    days_left=left,
                    waste=waste,
                    action=_expiry_action(left, waste),
                )
            )
    return sorted(alerts, key=lambda a: (a.days_left, a.facility, a.medicine, a.batch_id))


def _expiry_action(left: int, waste: int) -> str:
    if left < 0:
        return "Expired: quarantine and dispose of it; do not dispense."
    if waste > 0:
        return f"Use first (FEFO); redistribute or return {waste} units before expiry."
    return "Dispense first (FEFO); forecast demand will use it before expiry."
