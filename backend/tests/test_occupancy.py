"""Occupancy is an estimate: the raw arithmetic is kept even when it goes negative."""

from footfall.domain.occupancy import estimate_occupancy


def test_estimate_adds_entries_and_subtracts_exits() -> None:
    result = estimate_occupancy(initial=2, entered=5, exited=3, adjustment_total=0)
    assert result.value == 4
    assert result.inconsistent is False


def test_manual_adjustment_is_included() -> None:
    assert estimate_occupancy(initial=0, entered=4, exited=1, adjustment_total=-2).value == 1


def test_negative_estimate_is_not_clamped_and_raises_the_alert() -> None:
    result = estimate_occupancy(initial=0, entered=1, exited=3, adjustment_total=0)
    assert result.value == -2
    assert result.inconsistent is True


def test_zero_is_consistent() -> None:
    assert estimate_occupancy(initial=1, entered=0, exited=1, adjustment_total=0).inconsistent is False
