import type { ReactNode } from 'react';
import type { Session, Source } from '../../api/schemas';
import { LoadFailure } from '../../components/LoadFailure';
import { useContent } from '../../content/context';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { useAutoSelectRun } from '../../state/useAutoSelectRun';
import { ActiveSession } from './ActiveSession';
import { DEMO_SAMPLE, DemoStart } from './DemoStart';
import { SourcePicker } from './SourcePicker';
import { StartForm } from './StartForm';

interface Props {
  readonly onNavigate: (tab: 'calibration' | 'history') => void;
}

interface BodyProps {
  readonly sources: readonly Source[];
  readonly sessions: readonly Session[];
  readonly source: Source;
  readonly onCorrection: () => void;
}

function Body({ sources, sessions, source, onCorrection }: BodyProps): ReactNode {
  const { api, sessionId, selectSource, selectSession, changed, server: { config } } = useApp();
  const camera = source.kind === 'camera';
  const own = sessions.filter((s) => s.sourceId === source.sourceId);
  const toTop = (): void => document.getElementById('overview-heading')?.focus();
  const deleted = (): void => {
    selectSession(null);
    changed();
    toTop(); // the button that was clicked no longer exists
  };
  const started = (s: Session): void => {
    selectSession(s.sessionId);
    changed();
    toTop(); // the counts appear above the form that started them
  };
  return (
    <>
      <SourcePicker sources={sources} sessions={own} sourceId={source.sourceId} sessionId={sessionId}
        onSource={selectSource} onSession={selectSession} />
      {sessionId ? (
        <ActiveSession api={api} sessionId={sessionId} source={source} onChanged={changed} onDeleted={deleted}
          onCorrection={onCorrection} />
      ) : null}
      {!camera || config?.cameras ? (
        <StartForm api={api} sourceId={source.sourceId} onStarted={started}
          cameraConfig={camera ? config : undefined} defaultDetector={source.suggestedDetector ?? 'yolox'} />
      ) : null}
    </>
  );
}

function NoSources({ onSetUp }: { readonly onSetUp: () => void }): ReactNode {
  const { t } = useContent();
  const { api } = useApp();
  const catalog = useResource((signal) => api.catalog(signal), 'overview-catalog');
  const demo = catalog.data?.items.find((clip) => clip.sampleId === DEMO_SAMPLE);
  return (
    <div className="panel empty">
      <p>{t('overview.noSources')}</p>
      <LoadFailure error={catalog.error} onRetry={catalog.reload} />
      <DemoStart clip={demo} />
      <button type="button" className={demo?.available && demo.suggestedLine ? undefined : 'primary'} onClick={onSetUp}>
        {t('overview.setUp')}
      </button>
    </div>
  );
}

function SourceWorkspace({ sources, sessions, onNavigate }: Props & {
  readonly sources: readonly Source[] | undefined;
  readonly sessions: readonly Session[];
}): ReactNode {
  const { sourceId } = useApp();
  if (!sources) return null;
  if (sources.length === 0) {
    return <NoSources onSetUp={() => onNavigate('calibration')} />;
  }
  const source = sources.find((item) => item.sourceId === sourceId);
  if (!source) return null;
  return <Body sources={sources} sessions={sessions} source={source} onCorrection={() => onNavigate('history')} />;
}

export function Overview({ onNavigate }: Props): ReactNode {
  const { t } = useContent();
  const { api, version } = useApp();
  const sources = useResource((signal) => api.listSources(signal), 'sources', version);
  const sessions = useResource((signal) => api.listSessions(signal), 'sessions', version);
  useAutoSelectRun(sources.data, sessions.data);
  const failed = sources.error ?? sessions.error;
  const retry = (): void => {
    sources.reload();
    sessions.reload();
  };

  return (
    <>
      <h2 id="overview-heading" tabIndex={-1}>{t('overview.heading')}</h2>
      <LoadFailure error={failed} onRetry={retry} />
      <SourceWorkspace sources={sources.data} sessions={sessions.data ?? []} onNavigate={onNavigate} />
    </>
  );
}
