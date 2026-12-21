import { useEffect } from 'react';
import type { Session, Source } from '../api/schemas';
import { useApp } from './AppContext';

/** Select the first source and its newest run when the visitor has not selected one yet. */
export function useAutoSelectRun(sources: readonly Source[] = [], sessions: readonly Session[] = []): void {
  const { sourceId, sessionId, selectSource, selectSession } = useApp();
  const firstSource = sources[0]?.sourceId;
  const newest = sessions.find((session) => session.sourceId === sourceId)?.sessionId;
  useEffect(() => {
    if (sourceId === null && firstSource) selectSource(firstSource);
  }, [sourceId, firstSource, selectSource]);
  useEffect(() => {
    if (sessionId === null && newest) selectSession(newest);
  }, [sessionId, newest, selectSession]);
}
