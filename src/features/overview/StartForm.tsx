import { useState, type FormEvent, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Session } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';

const SPEEDS = [1, 4, 16, 0] as const;
const MAX_OCCUPANCY = 100_000;

interface Props {
  readonly api: ApiClient;
  readonly sourceId: string;
  readonly onStarted: (session: Session) => void;
}

interface Options {
  readonly detector: 'motion' | 'yolox';
  readonly speed: number;
  readonly onDetector: (value: 'motion' | 'yolox') => void;
  readonly onSpeed: (value: number) => void;
}

function OptionFields({ detector, speed, onDetector, onSpeed }: Options): ReactNode {
  const { t } = useContent();
  return (
    <>
      <div className="field">
        <label htmlFor="detector">{t('start.detector')}</label>
        <select id="detector" value={detector} onChange={(e) => onDetector(e.target.value === 'yolox' ? 'yolox' : 'motion')}>
          <option value="motion">{t('start.detector.motion')}</option>
          <option value="yolox">{t('start.detector.yolox')}</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="speed">{t('start.speed')}</label>
        <select id="speed" value={speed} onChange={(e) => onSpeed(Number(e.target.value))}>
          {SPEEDS.map((s) => (
            <option key={s} value={s}>{s === 0 ? t('start.speed.max') : t('start.speed.times', { n: s })}</option>
          ))}
        </select>
      </div>
    </>
  );
}

export function StartForm({ api, sourceId, onStarted }: Props): ReactNode {
  const { t, has } = useContent();
  const [initial, setInitial] = useState('0');
  const [detector, setDetector] = useState<'motion' | 'yolox'>('motion');
  const [speed, setSpeed] = useState<number>(4);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const parsed = Number(initial);
  const valid = initial.trim() !== '' && Number.isInteger(parsed) && Math.abs(parsed) <= MAX_OCCUPANCY;

  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setProblem(null);
    api.startSession({ sourceId, initialOccupancy: parsed, detector, speed }).then(
      (session) => { setBusy(false); onStarted(session); },
      (failure: unknown) => { setBusy(false); setProblem(errorText(t, has, failure)); },
    );
  };

  return (
    <form className="panel start-form" onSubmit={submit} aria-labelledby="start-heading" noValidate>
      <h2 id="start-heading">{t('start.heading')}</h2>
      <div className="field">
        <label htmlFor="initial-occupancy">{t('start.initial')}</label>
        <input id="initial-occupancy" type="number" inputMode="numeric" value={initial} aria-invalid={!valid}
          aria-describedby="initial-help" onChange={(e) => setInitial(e.target.value)} />
        <p id="initial-help" className="hint">{valid ? t('start.initialHelp') : t('start.initialInvalid')}</p>
      </div>
      <OptionFields detector={detector} speed={speed} onDetector={setDetector} onSpeed={setSpeed} />
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="submit" className="primary" disabled={busy || !valid}>
        {busy ? t('common.loading') : t('start.submit')}
      </button>
    </form>
  );
}
