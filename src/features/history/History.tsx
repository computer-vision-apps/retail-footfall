import { useState, type ReactNode } from 'react';
import { RunContext } from '../../components/RunContext';
import { LoadFailure } from '../../components/LoadFailure';
import { useContent } from '../../content/context';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { useAutoSelectRun } from '../../state/useAutoSelectRun';
import { Adjustments } from './Adjustments';
import { TimelineBody } from './TimelineBody';

const BUCKETS = [5, 10, 30, 60] as const;

function Heading(): ReactNode {
  const { t } = useContent();
  return <h2 id="history-heading" tabIndex={-1}>{t('history.heading')}</h2>;
}

function useRestoreRun() {
  const { api, sourceId, sessionId, version } = useApp();
  const loadSources = sessionId === null && sourceId === null ? (signal: AbortSignal) => api.listSources(signal) : null;
  const loadSessions = sessionId === null ? (signal: AbortSignal) => api.listSessions(signal) : null;
  const sources = useResource(loadSources, 'history-sources', version);
  const sessions = useResource(loadSessions, 'history-sessions', version);
  useAutoSelectRun(sources.data, sessions.data);
  return {
    loading: sources.loading || sessions.loading,
    error: sources.error ?? sessions.error,
    retry: () => { sources.reload(); sessions.reload(); },
  };
}

export function History(): ReactNode {
  const { t } = useContent();
  const { api, sessionId, sourceId, version, changed } = useApp();
  const [bucketSeconds, setBucketSeconds] = useState<number>(10);
  const restore = useRestoreRun();
  const load = sessionId ? (signal: AbortSignal) => api.timeline(sessionId, bucketSeconds, signal) : null;
  const timeline = useResource(load, `timeline:${sessionId ?? ''}:${bucketSeconds}`, version);
  const loadSource = sourceId ? (signal: AbortSignal) => api.getSource(sourceId, signal) : null;
  const source = useResource(loadSource, `source:${sourceId ?? ''}`);

  if (sessionId === null) {
    return (
      <>
        <Heading />
        <LoadFailure error={restore.error} onRetry={restore.retry} />
        {!restore.error ? (
          <p className="panel empty">{t(restore.loading ? 'common.loading' : 'history.noSession')}</p>
        ) : null}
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
