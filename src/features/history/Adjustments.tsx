import { useState, type FormEvent, type ReactNode } from 'react';
import type { Adjustment } from '../../api/schemas';
import type { ApiClient } from '../../api/client';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { formatDateTime } from '../../lib/time';
import { useResource, type Resource } from '../../lib/useResource';

const LIMIT = 1000;
const MAX_REASON = 200;

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly timeZone: string;
  readonly onChanged: () => void;
}

/** A whole number within the limit, not zero. Empty is "not entered yet", not invalid. */
function amountProblem(amount: string): boolean {
  if (amount.trim() === '') return false;
  const n = Number(amount);
  return !Number.isInteger(n) || n === 0 || Math.abs(n) > LIMIT;
}

interface ListProps {
  readonly list: Resource<Adjustment[]>;
  readonly timeZone: string;
}

/** The recorded corrections. A list that failed to load is an error with a retry, never "none recorded". */
function Recorded({ list, timeZone }: ListProps): ReactNode {
  const { t, has, locale } = useContent();
  if (list.error) {
    return (
      <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: list.reload }}>
        {errorText(t, has, list.error)}
      </StatusMessage>
    );
  }
  if (!list.data) return list.loading ? <p className="muted">{t('common.loading')}</p> : null;
  if (list.data.length === 0) return <p className="muted">{t('adjust.none')}</p>;
  return (
    <ul className="adjustments">
      {list.data.map((a) => (
        <li key={a.adjustmentId}>
          <strong>{a.amount > 0 ? `+${a.amount}` : a.amount}</strong> {a.reason}
          <span className="muted"> {t('adjust.by', { actor: a.actor, time: formatDateTime(a.at, timeZone, locale) })}</span>
        </li>
      ))}
    </ul>
  );
}

/** Manual corrections to the occupancy estimate. Each one needs a reason and is kept as an auditable record. */
export function Adjustments({ api, sessionId, timeZone, onChanged }: Props): ReactNode {
  const { t, has } = useContent();
  const list = useResource((signal) => api.listAdjustments(sessionId, signal), `adjustments:${sessionId}`);
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const badAmount = amountProblem(amount);
  const valid = amount.trim() !== '' && !badAmount && reason.trim().length > 0;

  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (!valid) return;
    setProblem(null);
    api.addAdjustment(sessionId, Number(amount), reason.trim()).then(
      () => {
        setAmount('');
        setReason('');
        list.reload();
        onChanged();
      },
      (failure: unknown) => setProblem(errorText(t, has, failure)),
    );
  };

  return (
    <section className="panel" aria-labelledby="adjust-heading">
      <h3 id="adjust-heading">{t('adjust.heading')}</h3>
      <p className="muted">{t('adjust.intro')}</p>
      <form onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="adjust-amount">{t('adjust.amount')}</label>
          <input id="adjust-amount" type="number" inputMode="numeric" value={amount} aria-invalid={badAmount}
            aria-describedby={badAmount ? 'adjust-amount-hint adjust-amount-error' : 'adjust-amount-hint'}
            onChange={(e) => setAmount(e.target.value)} />
          <p id="adjust-amount-hint" className="hint">{t('adjust.amountHint')}</p>
          {badAmount ? <p id="adjust-amount-error" className="error-text">{t('adjust.amountInvalid')}</p> : null}
        </div>
        <div className="field">
          <label htmlFor="adjust-reason">{t('adjust.reason')}</label>
          <input id="adjust-reason" type="text" maxLength={MAX_REASON} value={reason} aria-describedby="adjust-reason-hint"
            onChange={(e) => setReason(e.target.value)} />
          <p id="adjust-reason-hint" className="hint">{t('adjust.reasonHint')}</p>
        </div>
        {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
        <button type="submit" className="primary" disabled={!valid}>{t('adjust.submit')}</button>
      </form>
      <Recorded list={list} timeZone={timeZone} />
    </section>
  );
}
