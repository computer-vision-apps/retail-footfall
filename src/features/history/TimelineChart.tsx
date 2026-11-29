import type { ReactNode } from 'react';
import type { Bucket } from '../../api/schemas';
import { useContent } from '../../content/context';
import { formatMediaTime } from '../../lib/time';

const W = 640;
const H = 220;
const PAD = { left: 36, right: 8, top: 12, bottom: 26 };

interface Props {
  readonly buckets: readonly Bucket[];
  readonly bucketSeconds: number;
}

/**
 * Entries and exits per time bucket. Entered bars are solid and exited bars are hatched, so the two read apart
 * without colour. The same numbers are in a table beside it, which is the primary text alternative.
 */
export function TimelineChart({ buckets, bucketSeconds }: Props): ReactNode {
  const { t } = useContent();
  const top = Math.max(1, ...buckets.flatMap((b) => [b.entered, b.exited]));
  const slots = Math.max(1, Math.max(...buckets.map((b) => b.index), 0) + 1);
  const slot = (W - PAD.left - PAD.right) / slots;
  const bar = Math.max(2, slot / 2 - 2);
  const y = (n: number): number => H - PAD.bottom - (n / top) * (H - PAD.top - PAD.bottom);
  const summary = t('chart.summary', {
    buckets: buckets.length,
    entered: buckets.reduce((s, b) => s + b.entered, 0),
    exited: buckets.reduce((s, b) => s + b.exited, 0),
  });
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary}>
        <defs>
          <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" className="hatch-bg" />
            <line x1="0" y1="0" x2="0" y2="6" className="hatch-line" />
          </pattern>
        </defs>
        <line className="axis" x1={PAD.left} y1={H - PAD.bottom} x2={W - PAD.right} y2={H - PAD.bottom} />
        <line className="axis" x1={PAD.left} y1={PAD.top} x2={PAD.left} y2={H - PAD.bottom} />
        <text className="tick" x={PAD.left - 6} y={y(top) + 4} textAnchor="end">{top}</text>
        <text className="tick" x={PAD.left - 6} y={H - PAD.bottom + 4} textAnchor="end">0</text>
        {buckets.map((b) => {
          const x = PAD.left + b.index * slot + 2;
          return (
            <g key={b.index}>
              <rect className="bar-in" x={x} y={y(b.entered)} width={bar} height={H - PAD.bottom - y(b.entered)} />
              <rect className="bar-out" x={x + bar + 1} y={y(b.exited)} width={bar} height={H - PAD.bottom - y(b.exited)} fill="url(#hatch)" />
            </g>
          );
        })}
        <text className="tick" x={PAD.left} y={H - 6}>{formatMediaTime(0)}</text>
        <text className="tick" x={W - PAD.right} y={H - 6} textAnchor="end">{formatMediaTime(slots * bucketSeconds)}</text>
      </svg>
      <figcaption>
        <span className="legend"><svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><rect width="12" height="12" className="bar-in" /></svg> {t('chart.entered')}</span>
        <span className="legend"><svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><rect width="12" height="12" fill="url(#hatch)" className="bar-out" /></svg> {t('chart.exited')}</span>
      </figcaption>
    </figure>
  );
}
