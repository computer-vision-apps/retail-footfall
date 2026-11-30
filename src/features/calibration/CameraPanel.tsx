import { useState, type FormEvent, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Clip } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';

const DEVICES = [0, 1, 2, 3] as const;

interface Props {
  readonly api: ApiClient;
  readonly maxMinutes: number;
  readonly onAdded: (clip: Clip) => void;
}

/**
 * Count from a camera on this computer. Nothing is switched on until the person has read the notice, ticked the
 * box and pressed the button.
 */
export function CameraPanel({ api, maxMinutes, onAdded }: Props): ReactNode {
  const { t, has } = useContent();
  const [device, setDevice] = useState(0);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (!agreed) return;
    setBusy(true);
    setProblem(null);
    api.addCamera(device).then(
      (clip) => {
        setBusy(false);
        onAdded(clip);
      },
      (failure: unknown) => {
        setBusy(false);
        setProblem(errorText(t, has, failure));
      },
    );
  };

  return (
    <form className="panel" aria-labelledby="camera-heading" onSubmit={submit} noValidate>
      <h3 id="camera-heading">{t('camera.heading')}</h3>
      <p id="camera-notice">{t('camera.notice', { minutes: maxMinutes })}</p>
      <div className="field">
        <label htmlFor="camera-device">{t('camera.device')}</label>
        <select id="camera-device" value={device} onChange={(e) => setDevice(Number(e.target.value))}>
          {DEVICES.map((n) => <option key={n} value={n}>{t('camera.deviceNumber', { n })}</option>)}
        </select>
      </div>
      <div className="check">
        <input id="camera-agree" type="checkbox" checked={agreed} aria-describedby="camera-notice"
          onChange={(e) => setAgreed(e.target.checked)} />
        <label htmlFor="camera-agree">{t('camera.agree')}</label>
      </div>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="submit" disabled={busy || !agreed}>{busy ? t('camera.busy') : t('camera.submit')}</button>
    </form>
  );
}
