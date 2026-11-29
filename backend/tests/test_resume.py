"""Restart protocol: rewind to rebuild tracker state, but only accept events emitted after the checkpoint."""

import pytest

from footfall.domain.geometry import EntrySide
from footfall.service.config import CountingConfig, LineConfig
from footfall.service.resume import rewind_start

LINE = LineConfig(0.6, 0.42, 0.4, 0.98, EntrySide.LEFT)


def config(**kwargs: object) -> CountingConfig:
    return CountingConfig(line=LINE, **kwargs)  # type: ignore[arg-type]


def test_rewind_never_goes_before_the_first_frame() -> None:
    assert rewind_start(config(), fps=12.0, checkpoint=5, warmup_frames=10) == 0


def test_rewind_covers_the_track_memory_and_the_detector_warmup() -> None:
    start = rewind_start(config(), fps=12.0, checkpoint=300, warmup_frames=10)
    # ttl 1.5 s + tracker age 1.0 s + qualification, at 12 fps, plus 10 warm-up frames
    assert 300 - start >= round((1.5 + 1.0) * 12) + 10


def test_rewind_is_aligned_to_the_stride_so_resumed_frames_keep_their_phase() -> None:
    for checkpoint in (100, 101, 257):
        assert rewind_start(config(stride=3), fps=12.0, checkpoint=checkpoint, warmup_frames=10) % 3 == 0


def test_a_longer_ttl_rewinds_further() -> None:
    short = rewind_start(config(track_ttl_seconds=1.0), 12.0, 400, 10)
    long = rewind_start(config(track_ttl_seconds=4.0), 12.0, 400, 10)
    assert long < short


def test_a_negative_checkpoint_is_rejected() -> None:
    with pytest.raises(ValueError, match="checkpoint"):
        rewind_start(config(), 12.0, -1, 10)
