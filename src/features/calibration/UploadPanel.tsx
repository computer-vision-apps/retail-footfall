import { useState, type FormEvent, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Clip } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';

const ACCEPT = 'video/mp4,video/webm';
const MAX_NAME = 80;

interface Props {
  readonly api: ApiClient;
  readonly onUploaded: (clip: Clip) => void;
  readonly maxSeconds: number;
  readonly maxBytes: number;
}

/** A label from the file name: no extension, no path, at most 80 characters. */
export function nameFromFile(file: File): string {
  return file.name.replace(/\.[^.]+$/, '').replace(/[\\/]/g, ' ').trim().slice(0, MAX_NAME) || 'Video';
}

/** Upload your own MP4 or WebM video. It then appears in the clip list like a sample. */
export function UploadPanel({ api, onUploaded, maxSeconds, maxBytes }: Props): ReactNode {
  const { t, has } = useContent();
  const { rememberVideo } = useApp();
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const choose = (chosen: File | null): void => {
    setFile(chosen);
    setProblem(null);
    if (chosen) setName(nameFromFile(chosen));
  };
  const submit = (event: FormEvent): void => {
    event.preventDefault();
    if (!file || !name.trim()) return;
    setBusy(true);
    setProblem(null);
    api.uploadVideo(file, name.trim()).then(
      (clip) => {
        setBusy(false);
        setFile(null);
        rememberVideo(clip.sampleId, file);
        onUploaded(clip);
      },
      (failure: unknown) => {
        setBusy(false);
        setProblem(errorText(t, has, failure));
      },
    );
  };

  return (
    <form className="panel" aria-labelledby="upload-heading" onSubmit={submit} noValidate>
      <h3 id="upload-heading">{t('upload.heading')}</h3>
      <p className="hint">
        {t('upload.limits', { minutes: Math.round(maxSeconds / 60), megabytes: Math.round(maxBytes / 1e6) })}{' '}
        {t('upload.privacy')}
      </p>
      <div className="field">
        <label htmlFor="upload-file">{t('upload.file')}</label>
        <input id="upload-file" type="file" accept={ACCEPT} onChange={(e) => choose(e.target.files?.[0] ?? null)} />
      </div>
      <div className="field">
        <label htmlFor="upload-name">{t('upload.name')}</label>
        <input id="upload-name" type="text" value={name} maxLength={MAX_NAME} onChange={(e) => setName(e.target.value)} />
      </div>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
      <button type="submit" className="primary" disabled={busy || !file || !name.trim()}>
        {busy ? t('upload.busy') : t('upload.submit')}
      </button>
    </form>
  );
}
