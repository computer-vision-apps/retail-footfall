import type { KeyboardEvent, PointerEvent, ReactNode } from 'react';

interface Props {
  readonly letter: string;
  readonly label: string;
  /** Position in the frame's own pixel units (the SVG viewBox). */
  readonly x: number;
  readonly y: number;
  readonly frameWidth: number;
  readonly frameHeight: number;
  readonly onKeyDown: (event: KeyboardEvent<SVGGElement>) => void;
  readonly onGrab: (event: PointerEvent<SVGGElement>) => void;
  readonly onRelease: () => void;
}

/** One end point of the doorway line: a large hit area for touch, a visible dot, and a focus ring. */
export function Handle(props: Props): ReactNode {
  const { letter, label, x, y, frameWidth, frameHeight, onKeyDown, onGrab, onRelease } = props;
  return (
    <g className="handle" role="button" tabIndex={0} aria-label={label} aria-describedby="line-keys-help"
      onKeyDown={onKeyDown} onPointerDown={onGrab} onPointerUp={onRelease}>
      <circle className="handle-hit" cx={x} cy={y} r={frameWidth * 0.04} />
      <circle className="handle-dot" cx={x} cy={y} r={frameWidth * 0.014} />
      <text className="handle-text" x={x + frameWidth * 0.022} y={y - frameHeight * 0.02}>{letter}</text>
    </g>
  );
}
