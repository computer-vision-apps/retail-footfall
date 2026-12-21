import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import type { Clip, ServerConfig } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';

const DEVICES = [0, 1, 2, 3] as const;

interface Props {
  readonly config: ServerConfig;
  readonly onAdded: (clip: Clip) => void;
}

/**
 * Count from a camera on this computer. Nothing is switched on until the person has read the notice, ticked the
 * box and pressed the button.
 */
export function CameraPanel({ config, onAdded }: Props): ReactNode {
  const { t, has } = useContent();
  const { api, server } = useApp();
  const pending = useRef(false);
  const [device, setDevice] = useState(0);
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (pending.current || !config.cameras || !agreed) return;
    const form = event.currentTarget;
    pending.current = true;
    setBusy(true);
    setProblem(null);
    try {
      if (!await server.confirm(config) || !form.isConnected) return;
      const clip = await api.addCamera(device);
      if (form.isConnected) onAdded(clip);
    } catch (failure) {
      setProblem(errorText(t, has, failure));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  return (
    <form className="panel" aria-labelledby="camera-heading" onSubmit={(event) => { void submit(event); }} noValidate>
      <h3 id="camera-heading">{t('camera.heading')}</h3>
      <p id="camera-notice">{t('camera.notice', { minutes: config.cameraMaxSeconds / 60 })}</p>
      <div className="field">
        <label htmlFor="camera-device">{t('camera.device')}</label>
        <select id="camera-device" value={device} disabled={busy} onChange={(e) => setDevice(Number(e.target.value))}>
          {DEVICES.map((n) => <option key={n} value={n}>{t('camera.deviceNumber', { n })}</option>)}
        </select>
      </div>
      <div className="check">
        <input id="camera-agree" type="checkbox" checked={agreed} disabled={busy} aria-describedby="camera-notice"
          onChange={(e) => setAgreed(e.target.checked)} />
        <label htmlFor="camera-agree">{t('camera.agree')}</label>
      </div>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="submit" disabled={busy || !agreed}>{busy ? t('camera.busy') : t('camera.submit')}</button>
    </form>
  );
}
