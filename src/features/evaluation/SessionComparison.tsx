import type { ReactNode } from 'react';
import { ApiError } from '../../api/client';
import type { Evaluation } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { formatMediaTime } from '../../lib/time';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';

type Available = Extract<Evaluation, { available: true }>;

function Figure({ label, value }: { readonly label: string; readonly value: string }): ReactNode {
  return (
    <div className="kpi">
      <dt>{label}</dt>
      <dd className="kpi-value">{value}</dd>
    </div>
  );
}

function Comparison({ data }: { readonly data: Available }): ReactNode {
  const { t, formatNumber } = useContent();
  return (
    <>
      <p>{t('eval.session.annotation', { annotation: data.annotation, seconds: data.toleranceSeconds })}</p>
      <dl className="kpis">
        <Figure label={t('eval.truth')} value={t('eval.inOut', { in: data.truth.in, out: data.truth.out })} />
        <Figure label={t('eval.predicted')} value={t('eval.inOut', { in: data.predicted.in, out: data.predicted.out })} />
        <Figure label={t('eval.missed')} value={formatNumber(data.missedCrossings)} />
        <Figure label={t('eval.falsePositives')} value={formatNumber(data.falsePositives)} />
        <Figure label={t('eval.swaps')} value={formatNumber(data.directionSwaps)} />
      </dl>
      <TableScroll label={t('eval.events.caption')}>
        <table>
          <caption>{t('eval.events.caption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('events.time')}</th>
              <th scope="col">{t('events.direction')}</th>
              <th scope="col">{t('eval.outcome')}</th>
            </tr>
          </thead>
          <tbody>
            {data.events.map((e) => (
              <tr key={`${e.frame}-${e.direction}-${e.outcome}`}>
                <td className="num">{formatMediaTime(e.mediaSeconds)}</td>
                <td>{t(e.direction === 'IN' ? 'events.in' : 'events.out')}</td>
                <td>{t(`eval.outcome.${e.outcome}`)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
    </>
  );
}

const isNotFinished = (error: unknown): boolean => error instanceof ApiError && error.status === 409;

/** Which plain-words status line, if any, replaces the comparison. */
export function statusKey(sessionId: string | null, error: unknown, data: Evaluation | undefined): string | null {
  if (sessionId === null) return 'eval.session.none';
  if (isNotFinished(error)) return 'eval.session.notFinished';
  return data && !data.available ? 'eval.session.noTruth' : null;
}

/** The finished session's events set against the clip's scripted ground truth. */
export function SessionComparison(): ReactNode {
  const { t, has } = useContent();
  const { api, sessionId, version } = useApp();
  const load = sessionId ? (signal: AbortSignal) => api.evaluation(sessionId, signal) : null;
  const result = useResource(load, `evaluation:${sessionId ?? ''}`, version);
  const other = result.error && !isNotFinished(result.error) ? result.error : undefined;
  const key = statusKey(sessionId, result.error, result.data);
  const message = key ? t(key) : null;

  return (
    <section className="panel" aria-labelledby="session-eval-heading">
      <h3 id="session-eval-heading">{t('eval.session.heading')}</h3>
      {message ? <p className="muted">{message}</p> : null}
      {other ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: result.reload }}>
          {errorText(t, has, other)}
        </StatusMessage>
      ) : null}
      {result.data?.available ? <Comparison data={result.data} /> : null}
    </section>
  );
}
