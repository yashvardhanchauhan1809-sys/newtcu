"""Business rules that turn forecasts into decisions. Every threshold lives here."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    """Tunable business rules. Durations are in days and quantities in stock units."""

    critical_days: float = 7.0  # cover at or below this is a critical stockout risk
    warning_days: float = 14.0  # cover at or below this needs action
    target_cover_days: int = 21  # replenish recipients up to this much cover
    donor_reserve_days: int = 14  # a donor always keeps this much demand in stock
    expiry_window_days: int = 30  # batches expiring within this window are flagged
    min_shelf_days: int = 14  # a shipped batch must keep this much shelf life on arrival
    max_distance_km: float = 250.0  # longest route considered for a transfer
    km_per_day: float = 300.0  # average road speed used to estimate transit time
    vehicle_capacity_units: int = 500  # most units one transfer trip can carry
    service_level_z: float = 1.65  # safety-stock factor, about a 95 % service level
    trend_alert_pct: float = 2.0  # rising demand above this %/day is reported as a cause
    max_data_age_days: int = 2  # stock records older than this are flagged
    projection_days: int = 14  # horizon of the stock projection on the dashboard

    def __post_init__(self) -> None:
        """Reject rules that contradict each other."""
        if not 0 <= self.critical_days <= self.warning_days:
            raise ValueError("critical_days must be between 0 and warning_days")
        if self.target_cover_days < self.warning_days:
            raise ValueError("target_cover_days must be at least warning_days")
        if self.km_per_day <= 0 or self.vehicle_capacity_units <= 0:
            raise ValueError("km_per_day and vehicle_capacity_units must be positive")
        if self.service_level_z < 0:
            raise ValueError("service_level_z cannot be negative")
