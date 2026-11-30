import type { Line, TrackTimeline } from '../api/schemas';
import type { StageSize } from '../components/VideoStage';
import { drawDoorLine } from './overlay';

const TRAIL_SECONDS = 1.5;
const FLASH_SECONDS = 0.6;
const BOX_COLOR = '#4da3ff';
const TRAIL_COLOR = 'rgba(255, 196, 0, 0.9)';
const FLASH = { IN: '#2ecc71', OUT: '#ff9f1c' } as const;

type Box = readonly [number, number, number, number]; // x1, y1, x2, y2 in 1/scale of the frame

export interface IndexedTimeline {
  readonly fps: number;
  readonly scale: number;
  readonly frameIndices: readonly number[];
  readonly boxes: ReadonlyMap<number, ReadonlyArray<readonly [number, Box]>>; // frame -> [track, box][]
  readonly trails: ReadonlyMap<number, ReadonlyArray<readonly [number, number, number]>>; // track -> [frame, x, y][]
  readonly events: TrackTimeline['events'];
}

/** Reorganise the API document once, so drawing a frame is a lookup rather than a scan. */
export function indexTimeline(doc: TrackTimeline): IndexedTimeline {
  const boxes = new Map<number, Array<readonly [number, Box]>>();
  const trails = new Map<number, Array<readonly [number, number, number]>>();
  for (const [frame, tracks] of doc.frames) {
    const here: Array<readonly [number, Box]> = [];
    for (const [id, x1, y1, x2, y2] of tracks) {
      here.push([id, [x1, y1, x2, y2]]);
      const trail = trails.get(id) ?? [];
      trail.push([frame, (x1 + x2) / 2, y2]); // the foot point: what the line is crossed with
      trails.set(id, trail);
    }
    boxes.set(frame, here);
  }
  const frameIndices = doc.frames.map(([f]) => f);
  return { fps: doc.fps, scale: doc.scale, frameIndices, boxes, trails, events: doc.events };
}

/** The last recorded frame at or before ``seconds`` (frames are skipped when one in N is analysed). */
export function frameAt(timeline: IndexedTimeline, seconds: number): number | null {
  const wanted = Math.floor(seconds * timeline.fps + 1e-6);
  const list = timeline.frameIndices;
  let low = 0;
  let high = list.length - 1;
  let found: number | null = null;
  while (low <= high) {
    const middle = (low + high) >> 1;
    const value = list[middle] ?? 0;
    if (value <= wanted) {
      found = value;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

/** Crossings counted within the last ``FLASH_SECONDS`` before ``frame``. */
export function recentCrossings(timeline: IndexedTimeline, frame: number): TrackTimeline['events'] {
  const window = FLASH_SECONDS * timeline.fps;
  return timeline.events.filter((e) => e.frame <= frame && frame - e.frame <= window);
}

export interface OverlayText {
  readonly in: string;
  readonly out: string;
}

interface DrawOptions {
  readonly size: StageSize;
  readonly line: Line;
  readonly showTracks: boolean;
  readonly reducedMotion: boolean;
  readonly text: OverlayText;
}

function drawBoxes(context: CanvasRenderingContext2D, timeline: IndexedTimeline, frame: number, size: StageSize): void {
  const sx = size.width / timeline.scale;
  const sy = size.height / timeline.scale;
  const window = TRAIL_SECONDS * timeline.fps;
  context.font = `${Math.round(size.height / 30)}px sans-serif`;
  for (const [id, [x1, y1, x2, y2]] of timeline.boxes.get(frame) ?? []) {
    const trail = (timeline.trails.get(id) ?? []).filter(([f]) => f <= frame && frame - f <= window);
    context.strokeStyle = TRAIL_COLOR;
    context.beginPath();
    trail.forEach(([, x, y], i) => (i === 0 ? context.moveTo(x * sx, y * sy) : context.lineTo(x * sx, y * sy)));
    context.stroke();
    context.strokeStyle = BOX_COLOR;
    context.strokeRect(x1 * sx, y1 * sy, (x2 - x1) * sx, (y2 - y1) * sy);
    context.fillStyle = BOX_COLOR;
    context.fillText(`#${id}`, x1 * sx, Math.max(y1 * sy - 4, 12));
  }
}

/** Everything drawn over the video at ``seconds``: line, boxes, numbers, trails and a flash on each count. */
export function drawTracks(
  context: CanvasRenderingContext2D,
  timeline: IndexedTimeline,
  seconds: number,
  options: DrawOptions,
): void {
  const { size } = options;
  const frame = frameAt(timeline, seconds);
  drawDoorLine(context, options.line, size, options.text.in);
  if (frame === null || !options.showTracks) return;
  context.lineWidth = Math.max(2, size.height / 300);
  drawBoxes(context, timeline, frame, size);
  if (options.reducedMotion) return; // no flashing for people who asked for less motion; the table lists counts
  for (const event of recentCrossings(timeline, frame)) {
    context.strokeStyle = FLASH[event.direction];
    context.lineWidth = Math.max(6, size.height / 80);
    context.beginPath();
    context.moveTo(options.line.ax * size.width, options.line.ay * size.height);
    context.lineTo(options.line.bx * size.width, options.line.by * size.height);
    context.stroke();
    context.fillStyle = FLASH[event.direction];
    context.font = `bold ${Math.round(size.height / 16)}px sans-serif`;
    const label = event.direction === 'IN' ? options.text.in : options.text.out;
    context.fillText(`${label} +1`, options.line.bx * size.width + 8, options.line.by * size.height);
  }
}
