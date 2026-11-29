import type { ReactNode } from 'react';
import type { Session, Source } from '../../api/schemas';
import { useContent } from '../../content/context';
import { formatDateTime } from '../../lib/time';

interface Props {
  readonly sources: readonly Source[];
  readonly sessions: readonly Session[];
  readonly sourceId: string;
  readonly sessionId: string | null;
  readonly onSource: (id: string) => void;
  readonly onSession: (id: string) => void;
}

export function SourcePicker({ sources, sessions, sourceId, sessionId, onSource, onSession }: Props): ReactNode {
  const { t, locale } = useContent();
  const zone = sources.find((s) => s.sourceId === sourceId)?.timezone ?? 'UTC';
  return (
    <div className="picker">
      <div className="field">
        <label htmlFor="source-select">{t('picker.source')}</label>
        <select id="source-select" value={sourceId} onChange={(e) => onSource(e.target.value)}>
          {sources.map((s) => (
            <option key={s.sourceId} value={s.sourceId}>
              {s.name} ({s.sampleId})
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="session-select">{t('picker.session')}</label>
        <select
          id="session-select"
          value={sessionId ?? ''}
          disabled={sessions.length === 0}
          onChange={(e) => onSession(e.target.value)}
        >
          {sessions.length === 0 ? <option value="">{t('picker.noSessions')}</option> : null}
          {sessions.map((s) => (
            <option key={s.sessionId} value={s.sessionId}>
              {formatDateTime(s.startedAt, zone, locale)} {'—'} {t(`status.${s.status}`)}
            </option>
          ))}
        </select>
      </div>
    </div>
  );
}
