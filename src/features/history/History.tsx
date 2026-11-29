import { useState, type ReactNode } from 'react';
import { RunContext } from '../../components/RunContext';
import { useContent } from '../../content/context';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { Adjustments } from './Adjustments';
import { TimelineBody } from './TimelineBody';

const BUCKETS = [5, 10, 30, 60] as const;

function Heading(): ReactNode {
  const { t } = useContent();
  return <h2 id="history-heading" tabIndex={-1}>{t('history.heading')}</h2>;
}

export function History(): ReactNode {
  const { t } = useContent();
  const { api, sessionId, sourceId, version, changed } = useApp();
  const [bucketSeconds, setBucketSeconds] = useState<number>(10);
  const load = sessionId ? (signal: AbortSignal) => api.timeline(sessionId, bucketSeconds, signal) : null;
  const timeline = useResource(load, `timeline:${sessionId ?? ''}:${bucketSeconds}`, version);
  const loadSource = sourceId ? (signal: AbortSignal) => api.getSource(sourceId, signal) : null;
  const source = useResource(loadSource, `source:${sourceId ?? ''}`);

  if (sessionId === null) {
    return (
      <>
        <Heading />
        <p className="panel empty">{t('history.noSession')}</p>
      </>
    );
  }
  return (
    <>
      <Heading />
      <RunContext />
      <section className="panel" aria-labelledby="timeline-heading">
        <h3 id="timeline-heading">{t('history.timeline')}</h3>
        <div className="field">
          <label htmlFor="bucket-size">{t('history.bucket')}</label>
          <select id="bucket-size" value={bucketSeconds} onChange={(e) => setBucketSeconds(Number(e.target.value))}>
            {BUCKETS.map((b) => (
              <option key={b} value={b}>{t('history.seconds', { n: b })}</option>
            ))}
          </select>
        </div>
        <TimelineBody timeline={timeline} bucketSeconds={bucketSeconds} />
        <p><a href={api.exportUrl(sessionId)} download>{t('history.export')}</a></p>
        <p className="muted">{t('history.exportNote')}</p>
      </section>
      <Adjustments api={api} sessionId={sessionId} timeZone={source.data?.value.timezone ?? 'UTC'} onChanged={changed} />
    </>
  );
}
