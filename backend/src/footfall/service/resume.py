"""Crash/restart protocol.

Track IDs and the learned background do not survive a restart, so a resumed run starts a fresh pipeline a
little *before* the checkpoint, to rebuild track state. Events emitted before the checkpoint were already
stored and are discarded on replay (see ``CountingPipeline(accept_from_frame=...)``); only later events count.
A crossing that was still pending exactly at the checkpoint can be lost. That loss is reported, never hidden.
"""

import math

from footfall.service.config import CountingConfig


def rewind_start(config: CountingConfig, fps: float, checkpoint: int, warmup_frames: int) -> int:
    """First frame to decode when resuming from ``checkpoint`` (a frame index), aligned to the stride."""
    if checkpoint < 0:
        raise ValueError("checkpoint must not be negative")
    memory_seconds = config.track_ttl_seconds + config.tracker_max_age_seconds
    qualify_seconds = config.min_track_frames * config.stride / fps
    frames_back = math.ceil((memory_seconds + qualify_seconds) * fps) + warmup_frames * config.stride
    start = max(checkpoint - frames_back, 0)
    return start - start % config.stride
