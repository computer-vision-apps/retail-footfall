import type { ReactNode } from 'react';
import { ApiError } from '../../api/client';
import { RunContext } from '../../components/RunContext';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { MeasuredResults } from './MeasuredResults';
import { RealResults } from './RealResults';
import { SessionComparison } from './SessionComparison';

export function Evaluation(): ReactNode {
  const { t, has } = useContent();
  const { api } = useApp();
  const results = useResource((signal) => api.results(signal), 'results');
  const real = useResource((signal) => api.realResults(signal), 'real-results');
  const missing = results.error instanceof ApiError && results.error.code === 'not_available';
  return (
    <>
      <h2 id="evaluation-heading" tabIndex={-1}>{t('eval.heading')}</h2>
      <p>{t('eval.intro')}</p>
      <RunContext />
      <SessionComparison />
      {real.data ? <RealResults results={real.data} /> : <p className="muted">{t('real.missing')}</p>}
      <h3 id="synthetic-heading">{t('real.synthetic.heading')}</h3>
      <p>{t('real.synthetic.intro')}</p>
      {missing ? <StatusMessage kind="info">{t('eval.results.missing')}</StatusMessage> : null}
      {results.error && !missing ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: results.reload }}>{errorText(t, has, results.error)}</StatusMessage>
      ) : null}
      {results.data ? <MeasuredResults results={results.data} /> : null}
    </>
  );
}
