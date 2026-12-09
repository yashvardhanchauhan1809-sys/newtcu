"""Demand forecasting with damped-trend Holt smoothing.

Holt's linear method tracks the demand level and trend from daily consumption. Damping
(phi below 1) makes the trend fade over the horizon, so short-term noise is not
extrapolated indefinitely. The model is deterministic and needs only consumption history.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt
from typing import Final

ALPHA: Final = 0.4  # smoothing factor for the level
BETA: Final = 0.2  # smoothing factor for the trend
PHI: Final = 0.9  # damping factor for the trend (1.0 gives undamped Holt)
MAX_HORIZON_DAYS: Final = 3650  # demand beyond ten years is not modelled


def _damped_sum(phi: float, steps: int) -> float:
    """Return phi + phi**2 + ... + phi**steps, the share of the trend still applied."""
    if steps <= 0:
        return 0.0
    if phi == 1.0:
        return float(steps)
    return phi * (1.0 - phi**steps) / (1.0 - phi)


@dataclass(frozen=True)
class Forecast:
    """Fitted demand model for one facility and medicine."""

    level: float  # demand per day at the last observation
    trend: float  # change in demand per day, per day
    residual_sd: float  # standard deviation of one-day-ahead forecast errors
    phi: float = PHI

    def demand_on_day(self, h: int) -> float:
        """Expected units consumed h days ahead (h of at least 1), never negative."""
        return max(0.0, self.level + _damped_sum(self.phi, h) * self.trend)

    @property
    def rate(self) -> float:
        """Expected demand for the next day, in units per day."""
        return self.demand_on_day(1)

    def demand_over(self, days: int) -> float:
        """Expected total units consumed over the next ``days`` days."""
        return sum(self.demand_on_day(h) for h in range(1, min(days, MAX_HORIZON_DAYS) + 1))

    def days_until_depleted(self, stock: float) -> float | None:
        """Fractional days until ``stock`` is used up, or None if demand never exhausts it."""
        if stock <= 0:
            return 0.0
        remaining = stock
        for h in range(1, MAX_HORIZON_DAYS + 1):
            demand = self.demand_on_day(h)
            if demand >= remaining:
                return (h - 1) + remaining / demand
            remaining -= demand
        return None

    def projection(self, stock: float, days: int) -> list[float]:
        """Expected stock on each of the next ``days`` days, index 0 being today."""
        return [round(max(0.0, stock - self.demand_over(d)), 1) for d in range(days + 1)]


def fit_holt(
    series: Sequence[float], *, alpha: float = ALPHA, beta: float = BETA, phi: float = PHI
) -> Forecast:
    """Fit damped Holt smoothing to a daily consumption series, oldest value first."""
    if len(series) < 2:
        raise ValueError("at least two daily observations are required")
    level = float(series[0])
    trend = float(series[1]) - level
    squared_error = 0.0
    for observed in series[1:]:
        predicted = level + phi * trend
        squared_error += (observed - predicted) ** 2
        new_level = alpha * observed + (1.0 - alpha) * predicted
        trend = beta * (new_level - level) + (1.0 - beta) * phi * trend
        level = new_level
    return Forecast(
        level=max(level, 0.0),
        trend=trend,
        residual_sd=sqrt(squared_error / (len(series) - 1)),
        phi=phi,
    )
