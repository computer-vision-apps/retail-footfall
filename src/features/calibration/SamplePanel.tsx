import { useDeferredValue, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Clip, Line } from '../../api/schemas';
import { useContent } from '../../content/context';
import { formatMediaTime } from '../../lib/time';
import { LineEditor } from './LineEditor';

interface Props {
  readonly api: ApiClient;
  readonly clips: readonly Clip[];
  readonly clip: Clip;
  readonly frame: number;
  readonly line: Line;
  readonly onSample: (sampleId: string) => void;
  readonly onFrame: (frame: number) => void;
  readonly onLine: (line: Line) => void;
}

export function SamplePanel({ api, clips, clip, frame, line, onSample, onFrame, onLine }: Props): ReactNode {
  const { t } = useContent();
  const shown = useDeferredValue(frame); // the picture follows the slider without a request per pixel of movement
  return (
    <section className="panel" aria-labelledby="sample-heading">
      <h3 id="sample-heading">{t('calibration.sample')}</h3>
      <div className="field">
        <label htmlFor="sample-select">{t('calibration.chooseSample')}</label>
        <select id="sample-select" value={clip.sampleId} onChange={(e) => onSample(e.target.value)}>
          {clips.map((c) => (
            <option key={c.sampleId} value={c.sampleId}>{c.title}</option>
          ))}
        </select>
      </div>
      <p className="muted">
        {t('calibration.sampleMeta', { seconds: Math.round(clip.durationSeconds), license: clip.license })}
      </p>
      <div className="field">
        <label htmlFor="frame-range">{t('calibration.frame', { time: formatMediaTime(shown / clip.fps) })}</label>
        <input id="frame-range" type="range" min={0} max={clip.frames - 1} value={frame}
          onChange={(e) => onFrame(Number(e.target.value))} />
      </div>
      <LineEditor clip={clip} imageUrl={api.frameUrl(clip.sampleId, shown)} line={line} onChange={onLine} />
    </section>
  );
}
