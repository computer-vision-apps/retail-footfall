import { useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import type { Clip, Line } from '../../api/schemas';
import { useContent } from '../../content/context';
import { inwardNormal, moveHandle, placeHandle, type Handle as HandleId } from '../../lib/geometry';
import { Handle } from './Handle';

const STEP = 0.01;
const BIG_STEP = 0.05;
const ARROW = 0.1;
const ARROWS: Record<string, readonly [number, number]> = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
};

interface Props {
  readonly clip: Clip;
  readonly imageUrl: string;
  readonly line: Line;
  readonly onChange: (line: Line) => void;
}

/**
 * The doorway line over a still frame. Drag an end point, or focus it and use the arrow keys (Shift for larger
 * steps). The numeric fields next to it are the complete keyboard alternative.
 */
export function LineEditor({ clip, imageUrl, line, onChange }: Props): ReactNode {
  const { t, formatNumber } = useContent();
  const svg = useRef<SVGSVGElement>(null);
  const [dragging, setDragging] = useState<HandleId | null>(null);
  const { width: w, height: h } = clip;

  const drag = (event: PointerEvent<SVGSVGElement>): void => {
    const box = svg.current?.getBoundingClientRect();
    if (dragging === null || !box || box.width === 0 || box.height === 0) return;
    const x = (event.clientX - box.left) / box.width;
    const y = (event.clientY - box.top) / box.height;
    onChange(placeHandle(line, dragging, x, y));
  };
  const handle = (id: HandleId, x: number, y: number): ReactNode => {
    const onKeyDown = (event: KeyboardEvent<SVGGElement>): void => {
      const dir = ARROWS[event.key];
      if (!dir) return;
      event.preventDefault();
      const step = event.shiftKey ? BIG_STEP : STEP;
      onChange(moveHandle(line, id, dir[0] * step, dir[1] * step));
    };
    const onGrab = (event: PointerEvent<SVGGElement>): void => {
      event.currentTarget.setPointerCapture(event.pointerId);
      setDragging(id);
    };
    const label = t(id === 'a' ? 'calibration.handleA' : 'calibration.handleB', {
      x: formatNumber(Math.round(x * 100)),
      y: formatNumber(Math.round(y * 100)),
    });
    return (
      <Handle letter={id.toUpperCase()} label={label} x={x * w} y={y * h} frameWidth={w} frameHeight={h}
        onKeyDown={onKeyDown} onGrab={onGrab} onRelease={() => setDragging(null)} />
    );
  };

  const [nx, ny] = inwardNormal(line, w, h);
  const middle = { x: ((line.ax + line.bx) / 2) * w, y: ((line.ay + line.by) / 2) * h };
  const tip = { x: middle.x + nx * w * ARROW, y: middle.y + ny * w * ARROW };
  return (
    <div className="editor">
      <img src={imageUrl} alt={t('calibration.frameAlt', { title: clip.title })} width={w} height={h} />
      <svg ref={svg} viewBox={`0 0 ${w} ${h}`} onPointerMove={drag} onPointerLeave={() => setDragging(null)}
        role="group" aria-label={t('calibration.overlay')} aria-describedby="placement-cue">
        <defs>
          <marker id="arrow-head" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
            <path d="M0 0 8 4 0 8Z" className="arrow-fill" />
          </marker>
        </defs>
        <line className="door" x1={line.ax * w} y1={line.ay * h} x2={line.bx * w} y2={line.by * h} />
        <line className="entry-arrow" x1={middle.x} y1={middle.y} x2={tip.x} y2={tip.y} markerEnd="url(#arrow-head)" />
        <text className="entry-label" x={tip.x + w * 0.01} y={tip.y}>{t('calibration.inLabel')}</text>
        {handle('a', line.ax, line.ay)}
        {handle('b', line.bx, line.by)}
      </svg>
      <p id="placement-cue" className="hint">{t('calibration.placementCue')}</p>
      <p id="line-keys-help" className="visually-hidden">{t('calibration.keysHelp')}</p>
    </div>
  );
}
