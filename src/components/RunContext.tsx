import type { ReactNode } from 'react';
import { useContent } from '../content/context';
import { formatDateTime } from '../lib/time';
import { useResource } from '../lib/useResource';
import { useApp } from '../state/AppContext';

/**
 * One line that says which source and which run a page is showing. History and Evaluation follow the run chosen on
 * the Overview page, and without this line nothing on those pages said which one that was.
 */
export function RunContext(): ReactNode {
  const { t, locale } = useContent();
  const { api, sessionId, version } = useApp();
  const loadRun = sessionId ? (signal: AbortSignal) => api.getSession(sessionId, signal) : null;
  const run = useResource(loadRun, `run:${sessionId ?? ''}`, version);
  const sourceId = run.data?.sourceId ?? null;
  const loadSource = sourceId ? (signal: AbortSignal) => api.getSource(sourceId, signal) : null;
  const source = useResource(loadSource, `run-source:${sourceId ?? ''}`);
  if (!run.data || !source.data) return null; // the page itself says when there is no run or it failed to load
  const { value } = source.data;
  return (
    <p className="run-context">
      {t('context.run', {
        source: value.name,
        started: formatDateTime(run.data.startedAt, value.timezone, locale),
        status: t(`status.${run.data.status}`),
      })}
    </p>
  );
}
