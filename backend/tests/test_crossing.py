"""Deterministic crossing fixtures. Every expected count here is known by construction."""

from collections.abc import Iterable

import pytest

from footfall.domain.crossing import CrossingConfig, CrossingEngine, CrossingEvent, Direction, TrackObservation
from footfall.domain.geometry import EntrySide, OrientedLine, Point

LINE = OrientedLine(Point(0, 100), Point(200, 100), EntrySide.RIGHT)  # INSIDE is y > 100
CONFIG = CrossingConfig(band=10, min_track_frames=3, track_ttl_frames=10, min_confidence=0.3)


def obs(track: int, frame: int, y: float, x: float = 100, confidence: float = 0.9) -> TrackObservation:
    return TrackObservation(track_id=track, frame_index=frame, point=Point(x, y), confidence=confidence)


def walk(track: int, ys: Iterable[float], start_frame: int = 0, x: float = 100) -> list[TrackObservation]:
    return [obs(track, start_frame + i, y, x) for i, y in enumerate(ys)]


def run(observations: Iterable[TrackObservation], config: CrossingConfig = CONFIG) -> list[CrossingEvent]:
    engine = CrossingEngine(LINE, config)
    events: list[CrossingEvent] = []
    for observation in observations:
        events.extend(engine.update(observation))
    return events


def directions(events: list[CrossingEvent]) -> list[Direction]:
    return [event.direction for event in events]


# Scenario [CNT-01] (docs/test-scenarios.md)
def test_outside_to_inside_counts_one_entry() -> None:
    assert directions(run(walk(1, [60, 70, 80, 95, 105, 120, 130]))) == [Direction.IN]


# Scenario [CNT-01] (docs/test-scenarios.md)
def test_inside_to_outside_counts_one_exit() -> None:
    assert directions(run(walk(1, [140, 130, 120, 105, 95, 80, 70]))) == [Direction.OUT]


# Scenario [CAL-06][CNT-09] (docs/test-scenarios.md)
def test_reversed_line_direction_swaps_entry_and_exit() -> None:
    reversed_line = OrientedLine(Point(200, 100), Point(0, 100), EntrySide.RIGHT)
    engine = CrossingEngine(reversed_line, CONFIG)
    events = [event for o in walk(1, [60, 70, 80, 95, 105, 120, 130]) for event in engine.update(o)]
    assert directions(events) == [Direction.OUT]


def test_event_records_the_frame_it_reached_the_new_side() -> None:
    (event,) = run(walk(1, [60, 70, 80, 95, 105, 120, 130]))
    assert event.frame_index == 5
    assert event.track_id == 1


# Scenario [CNT-02] (docs/test-scenarios.md)
def test_stationary_person_on_the_line_never_counts() -> None:
    assert run(walk(1, [100, 101, 99, 100, 102, 98, 100, 101, 99, 100])) == []


# Scenario [CNT-02] (docs/test-scenarios.md)
def test_jitter_inside_the_band_after_a_stable_side_never_counts() -> None:
    assert run(walk(1, [60, 70, 80, 95, 105, 95, 105, 95, 105, 95])) == []


# Scenario [CNT-02] (docs/test-scenarios.md)
def test_loitering_near_the_line_on_one_side_never_counts() -> None:
    assert run(walk(1, [85, 88, 92, 87, 85, 86, 88, 85, 89, 85])) == []


# Scenario [CNT-03] (docs/test-scenarios.md)
def test_backtrack_before_reaching_the_far_band_edge_does_not_count() -> None:
    assert run(walk(1, [60, 70, 80, 95, 105, 95, 80, 70])) == []


# Scenario [CNT-04] (docs/test-scenarios.md)
def test_loopback_across_and_back_counts_one_in_and_one_out() -> None:
    ys = [60, 70, 80, 95, 115, 125, 115, 95, 85, 70, 60]
    assert directions(run(walk(1, ys))) == [Direction.IN, Direction.OUT]


# Scenario [CNT-04] (docs/test-scenarios.md)
def test_reentry_after_a_valid_exit_counts_again() -> None:
    ys = [60, 70, 80, 120, 130, 80, 70, 120, 130]
    assert directions(run(walk(1, ys))) == [Direction.IN, Direction.OUT, Direction.IN]


# Scenario [CNT-11] (docs/test-scenarios.md)
def test_young_track_crossing_is_deferred_until_it_qualifies() -> None:
    events = run(walk(1, [80, 120, 125, 130], start_frame=10))
    assert directions(events) == [Direction.IN]
    assert events[0].frame_index == 11


# Scenario [CNT-11] (docs/test-scenarios.md)
def test_young_track_that_returns_before_qualifying_is_cancelled() -> None:
    assert run(walk(1, [80, 120, 80, 75, 70])) == []


# Scenario [CNT-11] (docs/test-scenarios.md)
def test_track_that_ends_before_qualifying_is_never_counted() -> None:
    engine = CrossingEngine(LINE, CONFIG)
    events = [event for o in walk(1, [80, 120]) for event in engine.update(o)]
    assert events == []
    assert engine.finish().unqualified_pending == 1


# Scenario [CNT-10] (docs/test-scenarios.md)
def test_crossing_at_the_last_frame_of_a_clip_is_counted_when_qualified() -> None:
    assert directions(run(walk(1, [60, 70, 80, 120]))) == [Direction.IN]


def test_track_that_starts_past_the_line_is_not_a_crossing() -> None:
    assert run(walk(1, [120, 125, 130, 135, 140])) == []


def test_track_starting_inside_the_band_adopts_its_first_stable_side_without_counting() -> None:
    assert run(walk(1, [100, 102, 105, 115, 125, 135])) == []


def test_low_confidence_observations_do_not_change_state() -> None:
    observations = [*walk(1, [60, 70, 80]), obs(1, 3, 130, confidence=0.1), obs(1, 4, 130, confidence=0.1)]
    assert run(observations) == []


# Scenario [CNT-07] (docs/test-scenarios.md)
def test_dropped_frames_within_ttl_still_count_the_crossing() -> None:
    observations = [obs(1, 0, 60), obs(1, 1, 70), obs(1, 2, 80), obs(1, 8, 130)]
    assert directions(run(observations)) == [Direction.IN]


# Scenario [CNT-07] (docs/test-scenarios.md)
def test_gap_longer_than_ttl_restarts_the_track_without_inferring_a_crossing() -> None:
    observations = [obs(1, 0, 60), obs(1, 1, 70), obs(1, 2, 80), obs(1, 50, 130), obs(1, 51, 135)]
    assert run(observations) == []


# Scenario [CNT-08] (docs/test-scenarios.md)
def test_duplicate_frame_is_ignored() -> None:
    observations = [*walk(1, [60, 70, 80, 120]), obs(1, 3, 120), obs(1, 3, 120)]
    assert directions(run(observations)) == [Direction.IN]


# Scenario [CNT-08] (docs/test-scenarios.md)
def test_out_of_order_frame_is_ignored_and_cannot_create_a_reverse_count() -> None:
    observations = [*walk(1, [60, 70, 80, 120, 130]), obs(1, 2, 60)]
    assert directions(run(observations)) == [Direction.IN]


def test_stale_observations_are_reported() -> None:
    engine = CrossingEngine(LINE, CONFIG)
    for observation in [*walk(1, [60, 70]), obs(1, 0, 60)]:
        engine.update(observation)
    assert engine.finish().stale_observations == 1


# Scenario [CNT-06] (docs/test-scenarios.md)
def test_id_switch_mid_crossing_misses_rather_than_double_counts() -> None:
    observations = [*walk(1, [60, 70, 80]), *walk(2, [120, 130, 140], start_frame=3)]
    assert run(observations) == []


# Scenario [CNT-06] (docs/test-scenarios.md)
def test_id_switch_after_a_crossing_does_not_double_count() -> None:
    observations = [*walk(1, [60, 70, 80, 120, 130]), *walk(2, [135, 140, 145], start_frame=5)]
    assert directions(run(observations)) == [Direction.IN]


# Scenario [CNT-12] (docs/test-scenarios.md)
def test_split_track_within_duplicate_radius_is_suppressed() -> None:
    config = CrossingConfig(
        band=10, min_track_frames=3, track_ttl_frames=10, min_confidence=0.3, duplicate_radius=15, duplicate_window=4
    )
    observations: list[TrackObservation] = []
    for i, y in enumerate([60, 70, 80, 120, 130]):
        observations += [obs(1, i, y, x=100), obs(2, i, y, x=105)]
    engine = CrossingEngine(LINE, config)
    events = [event for o in observations for event in engine.update(o)]
    assert directions(events) == [Direction.IN]
    assert engine.finish().suppressed_duplicates == 1


# Scenario [CNT-12] (docs/test-scenarios.md)
def test_two_people_side_by_side_outside_the_radius_both_count() -> None:
    config = CrossingConfig(
        band=10, min_track_frames=3, track_ttl_frames=10, min_confidence=0.3, duplicate_radius=15, duplicate_window=4
    )
    observations: list[TrackObservation] = []
    for i, y in enumerate([60, 70, 80, 120, 130]):
        observations += [obs(1, i, y, x=50), obs(2, i, y, x=150)]
    engine = CrossingEngine(LINE, config)
    assert directions([event for o in observations for event in engine.update(o)]) == [Direction.IN, Direction.IN]


def test_opposite_directions_are_never_treated_as_duplicates() -> None:
    config = CrossingConfig(
        band=10, min_track_frames=3, track_ttl_frames=10, min_confidence=0.3, duplicate_radius=15, duplicate_window=4
    )
    observations: list[TrackObservation] = []
    for i, (down, up) in enumerate(zip([60, 70, 80, 120, 130], [140, 130, 120, 80, 70], strict=True)):
        observations += [obs(1, i, down, x=100), obs(2, i, up, x=105)]
    engine = CrossingEngine(LINE, config)
    assert sorted(d.value for d in directions([e for o in observations for e in engine.update(o)])) == ["IN", "OUT"]


# Scenario [CNT-05] (docs/test-scenarios.md)
def test_walking_past_the_end_of_the_door_does_not_count() -> None:
    assert run(walk(1, [60, 70, 80, 120, 130], x=400)) == []


# Scenario [CNT-05] (docs/test-scenarios.md)
def test_going_around_the_end_of_the_door_does_not_count() -> None:
    observations = [*walk(1, [60, 70, 80]), obs(1, 3, 90, x=400), obs(1, 4, 110, x=400), *walk(1, [120, 130], 5)]
    assert run(observations) == []


def test_reset_forgets_tracks_after_a_stream_restart() -> None:
    engine = CrossingEngine(LINE, CONFIG)
    for observation in walk(1, [60, 70, 80]):
        engine.update(observation)
    engine.reset()
    assert engine.active_tracks == 0
    assert [event for o in walk(1, [120, 130, 140], start_frame=3) for event in engine.update(o)] == []


def test_ttl_expires_idle_tracks_and_bounds_memory() -> None:
    engine = CrossingEngine(LINE, CONFIG)
    for track in range(50):
        engine.update(obs(track, 0, 60))
    engine.update(obs(999, 100, 60))
    assert engine.active_tracks == 1


def test_confidence_is_the_running_mean_for_the_track() -> None:
    observations = [
        obs(1, 0, 60, confidence=0.8),
        obs(1, 1, 70, confidence=0.6),
        obs(1, 2, 80, confidence=0.8),
        obs(1, 3, 120, confidence=0.6),
    ]
    (event,) = run(observations)
    assert event.confidence == pytest.approx(0.7)


def test_replaying_the_same_observations_is_deterministic() -> None:
    observations = walk(1, [60, 70, 80, 120, 130, 80, 70]) + walk(2, [140, 130, 120, 80, 70], start_frame=2)
    assert run(observations) == run(observations)


@pytest.mark.parametrize(
    ("config_kwargs", "message"),
    [
        ({"band": -1}, "band"),
        ({"min_track_frames": 0}, "min_track_frames"),
        ({"track_ttl_frames": 0}, "track_ttl_frames"),
        ({"min_confidence": 1.5}, "min_confidence"),
        ({"duplicate_radius": -1}, "duplicate_radius"),
        ({"duplicate_window": -1}, "duplicate_window"),
    ],
)
def test_invalid_config_is_rejected(config_kwargs: dict[str, float], message: str) -> None:
    defaults: dict[str, float] = {"band": 10, "min_track_frames": 3, "track_ttl_frames": 10, "min_confidence": 0.3}
    with pytest.raises(ValueError, match=message):
        CrossingConfig(**{**defaults, **config_kwargs})  # type: ignore[arg-type]
