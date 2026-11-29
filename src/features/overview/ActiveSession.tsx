import { useEffect, useRef, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Source } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useSummary } from '../../lib/useSummary';
import { DeleteRun } from './DeleteRun';
import { LiveFeed } from './LiveFeed';
import { RecentEvents } from './RecentEvents';
import { SummaryPanel } from './SummaryPanel';

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly source: Source | undefined;
  readonly onChanged: () => void;
  readonly onDeleted: () => void;
}

/** The summary, the live picture and the latest crossings of the selected run. */
export function ActiveSession({ api, sessionId, source, onChanged, onDeleted }: Props): ReactNode {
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
          onResume={() => act(api.resumeSession(sessionId))} />
        {running ? (
          <button type="button" className="danger" onClick={() => act(api.stopSession(sessionId))}>
            {t('session.stop')}
          </button>
        ) : (
          <DeleteRun api={api} sessionId={sessionId} onDeleted={onDeleted} />
        )}
      </div>
      <LiveFeed api={api} sessionId={sessionId} running={running} ready={summary.hasData} />
      <RecentEvents api={api} sessionId={sessionId} timeZone={source?.timezone ?? 'UTC'}
        countKey={summary.entered + summary.exited} />
    </div>
  );
}
