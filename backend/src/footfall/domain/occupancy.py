"""Occupancy is arithmetic over counted events, so it is an estimate and never ground truth."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OccupancyEstimate:
    value: int
    inconsistent: bool


def estimate_occupancy(*, initial: int, entered: int, exited: int, adjustment_total: int) -> OccupancyEstimate:
    """Keep the raw result. A negative value signals miscounting, so it is flagged rather than clamped."""
    value = initial + entered - exited + adjustment_total
    return OccupancyEstimate(value=value, inconsistent=value < 0)
