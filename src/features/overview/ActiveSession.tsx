import { useEffect, useRef, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { SessionStatus, Source, Timing } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useSummary } from '../../lib/useSummary';
import { DeleteRun } from './DeleteRun';
import { LiveFeed } from './LiveFeed';
import { OverlayPlayback } from './OverlayPlayback';
import { RecentEvents } from './RecentEvents';
import { SummaryPanel } from './SummaryPanel';

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly source: Source | undefined;
  readonly onChanged: () => void;
  readonly onDeleted: () => void;
  readonly onCorrection?: () => void;
}

interface PictureProps {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly source: Source | undefined;
  readonly status: SessionStatus;
  readonly ready: boolean;
  readonly timing: Timing | null;
}

/** During a run, or after one that did not finish: the live picture. After a finished run: the overlay playback. */
function Picture({ api, sessionId, source, status, ready, timing }: PictureProps): ReactNode {
  const { t } = useContent();
  const running = status === 'RUNNING';
  const finished = status === 'COMPLETED' || status === 'STOPPED';
  if (!finished || !source || source.kind === 'camera') {
    return <LiveFeed api={api} sessionId={sessionId} running={running} ready={ready} />;
  }
  return (
    <section aria-labelledby="feed-heading" className="panel">
      <h2 id="feed-heading">{t('feed.heading')}</h2>
      <OverlayPlayback api={api} sessionId={sessionId} sampleId={source.sampleId} line={source.config.line}
        timing={timing} />
      <p className="muted">{t('overlay.caption')}</p>
    </section>
  );
}

/** The summary, the live picture and the latest crossings of the selected run. */
export function ActiveSession({ api, sessionId, source, onChanged, onDeleted, onCorrection }: Props): ReactNode {
  const { t, has } = useContent();
  const state = useSummary(api, sessionId);
  const { summary } = state;
  const status = summary?.status;
  const previous = useRef(status);
  useEffect(() => {
    // The Run list shows each run's status, so reload it when this run stops running (finished, stopped, failed).
    if (previous.current === 'RUNNING' && status !== undefined && status !== 'RUNNING') onChanged();
    previous.current = status;
  }, [status, onChanged]);
  const act = (call: Promise<unknown>): void => {
    call.then(() => { onChanged(); state.refresh(); }, () => undefined);
  };

  if (state.error && !summary) {
    return (
      <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: state.refresh }}>
        {errorText(t, has, state.error)}
      </StatusMessage>
    );
  }
  if (!summary) return <p className="muted">{t('common.loading')}</p>;
  const running = summary.status === 'RUNNING';
  return (
    <div className="grid-two">
      <div>
        <SummaryPanel summary={summary} source={source} connection={state.connection}
          freshness={state.freshness ?? summary.freshness} silent={state.silent}
          onResume={() => act(api.resumeSession(sessionId))} onCorrection={onCorrection} />
        {running ? (
          <button type="button" className="danger" onClick={() => act(api.stopSession(sessionId))}>
            {t('session.stop')}
          </button>
        ) : (
          <DeleteRun api={api} sessionId={sessionId} onDeleted={onDeleted} />
        )}
      </div>
      <Picture api={api} sessionId={sessionId} source={source} status={summary.status} ready={summary.hasData}
        timing={summary.timing} />
      <RecentEvents api={api} sessionId={sessionId} timeZone={source?.timezone ?? 'UTC'}
        countKey={summary.entered + summary.exited} />
    </div>
  );
}
