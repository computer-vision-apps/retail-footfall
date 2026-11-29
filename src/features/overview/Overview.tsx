import { useEffect, type ReactNode } from 'react';
import type { Session, Source } from '../../api/schemas';
import { LoadFailure } from '../../components/LoadFailure';
import { useContent } from '../../content/context';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { ActiveSession } from './ActiveSession';
import { SourcePicker } from './SourcePicker';
import { StartForm } from './StartForm';

interface Props {
  readonly onNavigate: (tab: 'calibration') => void;
}

/** Keeps a source and a run selected: the first source, and the newest run of the selected source. */
function useAutoSelect(sources: readonly Source[], sessions: readonly Session[]): void {
  const { sourceId, sessionId, selectSource, selectSession } = useApp();
  const firstSource = sources[0]?.sourceId;
  const newest = sessions.find((s) => s.sourceId === sourceId)?.sessionId;
  useEffect(() => {
    if (sourceId === null && firstSource) selectSource(firstSource);
  }, [sourceId, firstSource, selectSource]);
  useEffect(() => {
    if (sessionId === null && newest) selectSession(newest);
  }, [sessionId, newest, selectSession]);
}

interface BodyProps {
  readonly sources: readonly Source[];
  readonly sessions: readonly Session[];
  readonly source: Source;
}

function Body({ sources, sessions, source }: BodyProps): ReactNode {
  const { api, sessionId, selectSource, selectSession, changed } = useApp();
  const own = sessions.filter((s) => s.sourceId === source.sourceId);
  const deleted = (): void => {
    selectSession(null);
    changed();
    document.getElementById('overview-heading')?.focus(); // the button that was clicked no longer exists
  };
  const started = (s: Session): void => {
    selectSession(s.sessionId);
    changed();
  };
  return (
    <>
      <SourcePicker sources={sources} sessions={own} sourceId={source.sourceId} sessionId={sessionId}
        onSource={selectSource} onSession={selectSession} />
      <StartForm api={api} sourceId={source.sourceId} onStarted={started} />
      {sessionId ? (
        <ActiveSession api={api} sessionId={sessionId} source={source} onChanged={changed} onDeleted={deleted} />
      ) : null}
    </>
  );
}

function NoSources({ onSetUp }: { readonly onSetUp: () => void }): ReactNode {
  const { t } = useContent();
  return (
    <div className="panel empty">
      <p>{t('overview.noSources')}</p>
      <button type="button" className="primary" onClick={onSetUp}>
        {t('overview.setUp')}
      </button>
    </div>
  );
}

export function Overview({ onNavigate }: Props): ReactNode {
  const { t } = useContent();
  const { api, sourceId, version } = useApp();
  const sources = useResource((signal) => api.listSources(signal), 'sources', version);
  const sessions = useResource((signal) => api.listSessions(signal), 'sessions', version);
  useAutoSelect(sources.data ?? [], sessions.data ?? []);
  const failed = sources.error ?? sessions.error;
  const source = sources.data?.find((s) => s.sourceId === sourceId);
  const retry = (): void => {
    sources.reload();
    sessions.reload();
  };

  return (
    <>
      <h2 id="overview-heading" tabIndex={-1}>{t('overview.heading')}</h2>
      <LoadFailure error={failed} onRetry={retry} />
      {sources.data?.length === 0 ? <NoSources onSetUp={() => onNavigate('calibration')} /> : null}
      {sources.data && source ? <Body sources={sources.data} sessions={sessions.data ?? []} source={source} /> : null}
    </>
  );
}
