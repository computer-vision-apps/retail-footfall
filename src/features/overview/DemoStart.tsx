import { useRef, useState, type ReactNode } from 'react';
import type { Clip } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';
import { saveLine } from '../calibration/saveLine';

export const DEMO_SAMPLE = 'clear_single';

export function DemoStart({ clip }: { readonly clip: Clip | undefined }): ReactNode {
  const { t, has } = useContent();
  const { api, selectSource, selectSession, changed } = useApp();
  const pending = useRef(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const start = async (): Promise<void> => {
    if (pending.current || !clip?.available || !clip.suggestedLine) return;
    pending.current = true;
    setBusy(true);
    setProblem(null);
    try {
      // Re-read before retrying, including after a response was lost after persisting the source or run.
      const existing = (await api.listSources()).find((source) => source.sampleId === clip.sampleId);
      const source = existing ?? (await saveLine(api, {
        existing: undefined, sampleId: clip.sampleId, name: t('demo.source'), line: clip.suggestedLine,
      })).value;
      const previous = existing && (await api.listSessions()).find((run) =>
        run.sourceId === source.sourceId && ['QUEUED', 'RUNNING', 'COMPLETED'].includes(run.status));
      const session = previous || await api.startSession({
        sourceId: source.sourceId, initialOccupancy: 0, detector: 'motion', speed: 0,
      });
      selectSource(source.sourceId);
      selectSession(session.sessionId);
      changed();
      document.getElementById('overview-heading')?.focus();
    } catch (failure) {
      setProblem(errorText(t, has, failure));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  if (!clip?.available || !clip.suggestedLine) return null;
  return (
    <>
      <p>{t('demo.intro')}</p>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="button" className="primary" disabled={busy} onClick={() => void start()}>
        {busy ? t('demo.starting') : t('demo.try')}
      </button>
    </>
  );
}
