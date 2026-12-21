import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import type { ApiClient, Tracker } from '../../api/client';
import type { ServerConfig, Session } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';

const SPEEDS = [1, 4, 16, 0] as const;
const STRIDES = [1, 2, 3, 4] as const;
const TRACKERS = ['auto', 'bytetrack', 'sort', 'greedy'] as const;
type TrackerChoice = (typeof TRACKERS)[number];
const isTracker = (value: string): value is TrackerChoice => (TRACKERS as readonly string[]).includes(value);
const MAX_OCCUPANCY = 100_000;

interface Props {
  readonly api: ApiClient;
  readonly sourceId: string;
  readonly onStarted: (session: Session) => void;
  readonly defaultDetector?: 'motion' | 'yolox';
  readonly cameraConfig?: ServerConfig | undefined;
}

interface Options {
  readonly detector: 'motion' | 'yolox';
  readonly speed: number;
  readonly stride: number;
  readonly tracker: TrackerChoice;
  readonly onDetector: (value: 'motion' | 'yolox') => void;
  readonly onSpeed: (value: number) => void;
  readonly onStride: (value: number) => void;
  readonly onTracker: (value: TrackerChoice) => void;
}

function TrackerField({ tracker, onTracker }: Pick<Options, 'tracker' | 'onTracker'>): ReactNode {
  const { t } = useContent();
  return (
    <div className="field">
      <label htmlFor="tracker">{t('start.tracker')}</label>
      <select id="tracker" value={tracker} aria-describedby="tracker-help"
        onChange={(e) => onTracker(isTracker(e.target.value) ? e.target.value : 'auto')}>
        {TRACKERS.map((name) => <option key={name} value={name}>{t(`start.tracker.${name}`)}</option>)}
      </select>
      <p id="tracker-help" className="hint">{t('start.trackerHelp')}</p>
    </div>
  );
}

function OptionFields(options: Options): ReactNode {
  const { detector, speed, stride, onDetector, onSpeed, onStride } = options;
  const { t } = useContent();
  return (
    <>
      <div className="field">
        <label htmlFor="detector">{t('start.detector')}</label>
        <select id="detector" value={detector} aria-describedby="detector-help"
          onChange={(e) => onDetector(e.target.value === 'motion' ? 'motion' : 'yolox')}>
          <option value="yolox">{t('start.detector.yolox')}</option>
          <option value="motion">{t('start.detector.motion')}</option>
        </select>
        <p id="detector-help" className="hint">{t('start.detectorHelp')}</p>
      </div>
      <TrackerField tracker={options.tracker} onTracker={options.onTracker} />
      <div className="field">
        <label htmlFor="stride">{t('start.stride')}</label>
        <select id="stride" value={stride} aria-describedby="stride-help" onChange={(e) => onStride(Number(e.target.value))}>
          {STRIDES.map((s) => (
            <option key={s} value={s}>{t('start.stride.every', { n: s })}</option>
          ))}
        </select>
        <p id="stride-help" className="hint">{t('start.strideHelp')}</p>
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

export function StartForm({ api, sourceId, onStarted, defaultDetector = 'yolox', cameraConfig }: Props): ReactNode {
  const { t, has } = useContent();
  const { server } = useApp();
  const [initial, setInitial] = useState('0');
  const [chosenDetector, setDetector] = useState<'motion' | 'yolox' | null>(null);
  const detector = chosenDetector ?? defaultDetector;
  const [speed, setSpeed] = useState<number>(4);
  const [stride, setStride] = useState<number>(1);
  const [tracker, setTracker] = useState<TrackerChoice>('auto');
  const [busy, setBusy] = useState(false);
  const pending = useRef(false);
  const [problem, setProblem] = useState<string | null>(null);
  const parsed = Number(initial);
  const valid = initial.trim() !== '' && Number.isInteger(parsed) && Math.abs(parsed) <= MAX_OCCUPANCY;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (pending.current || !valid) return;
    pending.current = true;
    const form = event.currentTarget;
    setBusy(true);
    setProblem(null);
    const sampling = stride > 1 ? { stride } : {};
    const chosen: { tracker?: Tracker } = tracker === 'auto' ? {} : { tracker };
    try {
      if (cameraConfig && (!await server.confirm(cameraConfig) || !form.isConnected)) return;
      const session = await api.startSession({
        sourceId, initialOccupancy: parsed, detector, speed, ...sampling, ...chosen,
      });
      onStarted(session);
    } catch (failure) {
      setProblem(errorText(t, has, failure));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  return (
    <form className="panel start-form" onSubmit={(event) => { void submit(event); }} aria-labelledby="start-heading" noValidate>
      <h2 id="start-heading">{t('start.heading')}</h2>
      {cameraConfig ? <p>{t('camera.notice', { minutes: cameraConfig.cameraMaxSeconds / 60 })}</p> : null}
      <div className="field">
        <label htmlFor="initial-occupancy">{t('start.initial')}</label>
        <input id="initial-occupancy" type="number" inputMode="numeric" value={initial} aria-invalid={!valid}
          aria-describedby="initial-help" onChange={(e) => setInitial(e.target.value)} />
        <p id="initial-help" className="hint">{valid ? t('start.initialHelp') : t('start.initialInvalid')}</p>
      </div>
      <OptionFields detector={detector} speed={speed} stride={stride} tracker={tracker} onDetector={setDetector}
        onSpeed={setSpeed} onStride={setStride} onTracker={setTracker} />
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="submit" className="primary" disabled={busy || !valid}>
        {busy ? t('common.loading') : t('start.submit')}
      </button>
    </form>
  );
}
