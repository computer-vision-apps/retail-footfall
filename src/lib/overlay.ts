import type { Line } from '../api/schemas';
import type { StageSize } from '../components/VideoStage';
import { inwardNormal } from './geometry';

export const LINE_COLOR = '#2ecc71';
const ARROW_REACH = 0.06; // of the picture's height

/** The doorway line with an arrow pointing into the store, in canvas pixels. */
export function drawDoorLine(context: CanvasRenderingContext2D, line: Line, size: StageSize, label: string): void {
  const { width, height } = size;
  const ax = line.ax * width;
  const ay = line.ay * height;
  const bx = line.bx * width;
  const by = line.by * height;
  const [nx, ny] = inwardNormal(line, width, height);
  const mx = (ax + bx) / 2;
  const my = (ay + by) / 2;
  const reach = ARROW_REACH * height;
  context.lineWidth = Math.max(2, height / 240);
  context.strokeStyle = LINE_COLOR;
  context.fillStyle = LINE_COLOR;
  context.beginPath();
  context.moveTo(ax, ay);
  context.lineTo(bx, by);
  context.moveTo(mx, my);
  context.lineTo(mx + nx * reach, my + ny * reach);
  context.stroke();
  context.font = `${Math.round(height / 28)}px sans-serif`;
  context.fillText(label, mx + nx * reach + 4, my + ny * reach);
}
