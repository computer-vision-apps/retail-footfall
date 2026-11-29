import type { EntrySide, Line } from '../api/schemas';

/** Must stay in step with backend/src/footfall/domain/geometry.py (validate_normalized_line). */
export const MIN_LINE_LENGTH = 0.05;

export type LineIssue = 'outside_frame' | 'same_point' | 'too_short';

export function validateLine(line: Line): readonly LineIssue[] {
  const values = [line.ax, line.ay, line.bx, line.by];
  if (values.some((v) => !Number.isFinite(v) || v < 0 || v > 1)) return ['outside_frame'];
  if (line.ax === line.bx && line.ay === line.by) return ['same_point'];
  return Math.hypot(line.bx - line.ax, line.by - line.ay) < MIN_LINE_LENGTH ? ['too_short'] : [];
}

export const clamp01 = (value: number): number => Math.min(1, Math.max(0, value));

/**
 * Unit vector perpendicular to the line that points at the inside of the store (same rule as the backend).
 * It is computed in PIXELS (pass the frame size), because a perpendicular in normalized units is not
 * perpendicular on a 16:9 image.
 */
export function inwardNormal(line: Line, width = 1, height = 1): readonly [number, number] {
  const dx = (line.bx - line.ax) * width;
  const dy = (line.by - line.ay) * height;
  const length = Math.hypot(dx, dy);
  if (length === 0) return [0, 0];
  const sign = line.entrySide === 'right' ? 1 : -1;
  return [(-sign * dy) / length, (sign * dx) / length];
}

export const flipSide = (side: EntrySide): EntrySide => (side === 'left' ? 'right' : 'left');

export type Handle = 'a' | 'b';

/** Move one endpoint by a delta in normalized units, keeping it inside the frame. */
export function moveHandle(line: Line, handle: Handle, dx: number, dy: number): Line {
  return handle === 'a'
    ? { ...line, ax: clamp01(line.ax + dx), ay: clamp01(line.ay + dy) }
    : { ...line, bx: clamp01(line.bx + dx), by: clamp01(line.by + dy) };
}

/** Place one endpoint at an absolute normalized position (from a pointer), keeping it inside the frame. */
export function placeHandle(line: Line, handle: Handle, x: number, y: number): Line {
  return handle === 'a' ? { ...line, ax: clamp01(x), ay: clamp01(y) } : { ...line, bx: clamp01(x), by: clamp01(y) };
}

/** A percentage in a form field, rounded to a tenth, as a normalized value. */
export const fromPercent = (percent: number): number => Math.round(percent * 10) / 1000;
export const toPercent = (value: number): number => Math.round(value * 1000) / 10;
