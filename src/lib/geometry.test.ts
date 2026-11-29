import { describe, expect, it } from 'vitest';
import type { Line } from '../api/schemas';
import {
  MIN_LINE_LENGTH,
  clamp01,
  flipSide,
  fromPercent,
  inwardNormal,
  moveHandle,
  placeHandle,
  toPercent,
  validateLine,
} from './geometry';

const door: Line = { ax: 0.6, ay: 0.42, bx: 0.4, by: 0.98, entrySide: 'left' };

describe('validateLine (mirrors the backend rules)', () => {
  it('accepts a real doorway', () => {
    expect(validateLine(door)).toEqual([]);
  });

  it.each([
    [{ ...door, ax: -0.1 }, 'outside_frame'],
    [{ ...door, by: 1.2 }, 'outside_frame'],
    [{ ...door, ax: Number.NaN }, 'outside_frame'],
    [{ ...door, bx: 0.6, by: 0.42 }, 'same_point'],
    [{ ...door, bx: 0.6 + MIN_LINE_LENGTH / 2, by: 0.42 }, 'too_short'],
  ] as const)('rejects %j as %s', (line, issue) => {
    expect(validateLine(line)).toEqual([issue]);
  });

  it('accepts a line exactly at the minimum length', () => {
    expect(validateLine({ ...door, bx: 0.6 + MIN_LINE_LENGTH, by: 0.42 })).toEqual([]);
  });
});

describe('inwardNormal (same rule as the backend, in pixels)', () => {
  it('points at the inside for the door scene: toward the right and down', () => {
    const [nx, ny] = inwardNormal(door, 640, 360);
    expect(nx).toBeCloseTo(0.844, 3);
    expect(ny).toBeCloseTo(0.536, 3);
    expect(Math.hypot(nx, ny)).toBeCloseTo(1, 9);
  });

  it('flips when the entry side is flipped', () => {
    const [nx, ny] = inwardNormal({ ...door, entrySide: 'right' }, 640, 360);
    expect(nx).toBeLessThan(0);
    expect(ny).toBeLessThan(0);
  });

  it('is perpendicular to the line in pixel space, not in normalized space', () => {
    const [nx, ny] = inwardNormal(door, 640, 360);
    const dot = nx * (door.bx - door.ax) * 640 + ny * (door.by - door.ay) * 360;
    expect(dot).toBeCloseTo(0, 9);
  });

  it('returns a zero vector for a degenerate line instead of dividing by zero', () => {
    expect(inwardNormal({ ...door, bx: door.ax, by: door.ay })).toEqual([0, 0]);
  });
});

describe('editing helpers', () => {
  it('clamps to the frame', () => {
    expect(clamp01(-3)).toBe(0);
    expect(clamp01(7)).toBe(1);
    expect(clamp01(0.25)).toBe(0.25);
  });

  it('moves one end point by a delta and never leaves the frame', () => {
    expect(moveHandle(door, 'a', 0.01, -0.01)).toMatchObject({ ax: 0.61, ay: 0.41, bx: 0.4, by: 0.98 });
    expect(moveHandle(door, 'b', 0.9, 0.9)).toMatchObject({ bx: 1, by: 1, ax: 0.6 });
  });

  it('places an end point at an absolute position, clamped', () => {
    expect(placeHandle(door, 'b', 0.3, 1.4)).toMatchObject({ bx: 0.3, by: 1 });
    expect(placeHandle(door, 'a', -1, 0.5)).toMatchObject({ ax: 0, ay: 0.5 });
  });

  it('converts between percent fields and normalized values', () => {
    expect(fromPercent(42.5)).toBeCloseTo(0.425, 9);
    expect(toPercent(0.425)).toBe(42.5);
    expect(toPercent(fromPercent(33.3))).toBe(33.3);
  });

  it('swaps the entry side', () => {
    expect(flipSide('left')).toBe('right');
    expect(flipSide('right')).toBe('left');
  });
});
