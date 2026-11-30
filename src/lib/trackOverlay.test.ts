import { describe, expect, it, vi } from 'vitest';
import type { TrackTimeline } from '../api/schemas';
import { drawTracks, frameAt, indexTimeline, recentCrossings } from './trackOverlay';

const doc: TrackTimeline = {
  scale: 10000, width: 200, height: 100, fps: 10, stride: 2, complete: true, truncated: false,
  frames: [
    [0, [[1, 1000, 1000, 2000, 5000]]],
    [2, [[1, 1500, 1000, 2500, 5000], [2, 7000, 1000, 8000, 5000]]],
    [4, [[1, 2000, 1000, 3000, 5000]]],
  ],
  events: [{ frame: 4, direction: 'IN', track: 1 }],
};

function context() {
  return {
    clearRect: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn(), strokeRect: vi.fn(),
    fillText: vi.fn(), lineWidth: 1, strokeStyle: '', fillStyle: '', font: '',
  };
}

const line = { ax: 0.5, ay: 0, bx: 0.5, by: 1, entrySide: 'left' as const };
const text = { in: 'IN', out: 'OUT' };
const size = { width: 200, height: 100 };

describe('track overlay', () => {
  it('indexes boxes by frame and foot points by track', () => {
    const timeline = indexTimeline(doc);
    expect(timeline.frameIndices).toEqual([0, 2, 4]);
    expect(timeline.boxes.get(2)).toHaveLength(2);
    expect(timeline.trails.get(1)).toEqual([[0, 1500, 5000], [2, 2000, 5000], [4, 2500, 5000]]);
  });

  it('shows the last analysed frame at or before the playhead', () => {
    const timeline = indexTimeline(doc);
    expect(frameAt(timeline, 0)).toBe(0);
    expect(frameAt(timeline, 0.35)).toBe(2); // frame 3 was skipped (one frame in two)
    expect(frameAt(timeline, 10)).toBe(4);
    expect(frameAt(indexTimeline({ ...doc, frames: [[5, []]] }), 0.1)).toBeNull();
  });

  it('flashes a crossing for a moment after it was counted', () => {
    const timeline = indexTimeline(doc);
    expect(recentCrossings(timeline, 3)).toEqual([]);
    expect(recentCrossings(timeline, 4)).toHaveLength(1);
    expect(recentCrossings(timeline, 11)).toEqual([]);
  });

  it('draws boxes, numbers, paths and the flash, scaled to the canvas', () => {
    const ctx = context();
    drawTracks(ctx as unknown as CanvasRenderingContext2D, indexTimeline(doc), 0.4, {
      size, line, showTracks: true, reducedMotion: false, text,
    });
    expect(ctx.strokeRect).toHaveBeenCalledWith(40, 10, 20, 40);
    expect(ctx.fillText).toHaveBeenCalledWith('#1', 40, 12);
    expect(ctx.fillText).toHaveBeenCalledWith('IN +1', 108, 100);
  });

  it('draws only the line when tracks are hidden, and no flash for reduced motion', () => {
    const hidden = context();
    drawTracks(hidden as unknown as CanvasRenderingContext2D, indexTimeline(doc), 0.4, {
      size, line, showTracks: false, reducedMotion: false, text,
    });
    expect(hidden.strokeRect).not.toHaveBeenCalled();
    const calm = context();
    drawTracks(calm as unknown as CanvasRenderingContext2D, indexTimeline(doc), 0.4, {
      size, line, showTracks: true, reducedMotion: true, text,
    });
    expect(calm.strokeRect).toHaveBeenCalled();
    expect(calm.fillText).not.toHaveBeenCalledWith('IN +1', 108, 100);
  });
});
