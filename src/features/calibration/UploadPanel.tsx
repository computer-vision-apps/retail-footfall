import { useRef, useState, type FormEvent, type ReactNode } from 'react';
import type { Clip, ServerConfig } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';

const ACCEPT = 'video/mp4,video/webm';
const MAX_NAME = 80;

interface Props {
  readonly onUploaded: (clip: Clip) => void;
  readonly config: ServerConfig;
}

/** A label from the file name: no extension, no path, at most 80 characters. */
export function nameFromFile(file: File): string {
  return file.name.replace(/\.[^.]+$/, '').replace(/[\\/]/g, ' ').trim().slice(0, MAX_NAME) || 'Video';
}

function useUpload({ config, onUploaded }: Props) {
  const { t, has } = useContent();
  const { api, rememberVideo, server } = useApp();
  const input = useRef<HTMLInputElement>(null);
  const pending = useRef(false);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const choose = (chosen: File | null): void => {
    setFile(chosen);
    setProblem(null);
    setName(chosen ? nameFromFile(chosen) : '');
  };
  const tooLarge = file !== null && file.size > config.maxUploadBytes;
  const clear = (): void => {
    if (input.current) input.current.value = '';
    choose(null);
  };
  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (pending.current || !file || tooLarge || !name.trim()) return;
    const form = event.currentTarget;
    pending.current = true;
    setBusy(true);
    setProblem(null);
    try {
      if (!await server.confirm(config) || !form.isConnected) return;
      const clip = await api.uploadVideo(file, name.trim());
      rememberVideo(clip.sampleId, file);
      if (form.isConnected) {
        clear();
        onUploaded(clip);
      }
    } catch (failure) {
      setProblem(errorText(t, has, failure));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };
  return { input, name, setName, choose, tooLarge, problem, busy, file, submit };
}

/** Upload your own MP4 or WebM video. It then appears in the clip list like a sample. */
export function UploadPanel({ config, onUploaded }: Props): ReactNode {
  const { t } = useContent();
  const { input, name, setName, choose, tooLarge, problem, busy, file, submit } = useUpload({ config, onUploaded });
  const megabytes = config.maxUploadBytes / 1e6;
  return (
    <form className="panel" aria-labelledby="upload-heading" onSubmit={(event) => { void submit(event); }} noValidate>
      <h3 id="upload-heading">{t('upload.heading')}</h3>
      <p className="hint">
        {t('upload.limits', { minutes: config.maxUploadSeconds / 60, megabytes })}{' '}
        {t(config.mode === 'demo' ? 'upload.privacyDemo' : 'upload.privacy')}
      </p>
      <div className="field">
        <label htmlFor="upload-file">{t('upload.file')}</label>
        <input id="upload-file" ref={input} type="file" accept={ACCEPT} disabled={busy}
          onChange={(e) => choose(e.target.files?.[0] ?? null)} />
      </div>
      <div className="field">
        <label htmlFor="upload-name">{t('upload.name')}</label>
        <input id="upload-name" type="text" value={name} maxLength={MAX_NAME} disabled={busy}
          onChange={(e) => setName(e.target.value)} />
      </div>
      {tooLarge || problem ? (
        <StatusMessage kind="error">{tooLarge ? t('upload.tooLarge', { megabytes }) : problem}</StatusMessage>
      ) : null}
      <button type="submit" className="primary" disabled={busy || !file || tooLarge || !name.trim()}>
        {busy ? t('upload.busy') : t('upload.submit')}
      </button>
    </form>
  );
}
