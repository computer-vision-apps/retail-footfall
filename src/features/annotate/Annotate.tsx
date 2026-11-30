import { useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import type { Line } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { LineFields } from '../calibration/LineFields';
import { AnnotatePlayer } from './AnnotatePlayer';
import { MarksTable } from './MarksTable';
import { addMark, buildTruth, MAX_MARKS_FILE_BYTES, parseTruth, removeMark, type Mark } from './marks';

const DEFAULT_LINE: Line = { ax: 0.2, ay: 0.8, bx: 0.8, by: 0.8, entrySide: 'left' };
const SAFE_NAME = /[^a-z0-9-]/g;

/** A local object URL for the chosen video. Revoked when replaced or when the page closes. */
function useObjectUrl(): [string | null, (file: File | null) => void] {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);
  return [url, (file) => setUrl(file ? URL.createObjectURL(file) : null)];
}

function saveFile(name: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

interface SetupFields {
  readonly clip: string;
  readonly annotator: string;
  readonly fps: number;
  readonly setClip: (value: string) => void;
  readonly setAnnotator: (value: string) => void;
  readonly setFps: (value: number) => void;
}

interface SetupProps {
  readonly fields: SetupFields;
  readonly onVideo: (file: File | null) => void;
  readonly onMarksFile: (event: ChangeEvent<HTMLInputElement>) => void;
  readonly problem: string | null;
}

function SetupPanel({ fields, onVideo, onMarksFile, problem }: SetupProps): ReactNode {
  const { t } = useContent();
  const { clip, annotator, fps, setClip, setAnnotator, setFps } = fields;
  return (
    <section className="panel" aria-labelledby="annotate-setup">
      <h3 id="annotate-setup">{t('annotate.setup')}</h3>
      <div className="field">
        <label htmlFor="annotate-video">{t('annotate.chooseVideo')}</label>
        <input id="annotate-video" type="file" accept="video/mp4,video/webm"
          onChange={(e) => onVideo(e.target.files?.[0] ?? null)} />
      </div>
      <div className="field">
        <label htmlFor="annotate-open">{t('annotate.openMarks')}</label>
        <input id="annotate-open" type="file" accept="application/json,.json" onChange={onMarksFile} />
      </div>
      <div className="field">
        <label htmlFor="annotate-clip">{t('annotate.clip')}</label>
        <input id="annotate-clip" type="text" value={clip} maxLength={60} onChange={(e) => setClip(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="annotate-annotator">{t('annotate.annotator')}</label>
        <input id="annotate-annotator" type="text" value={annotator} maxLength={120}
          onChange={(e) => setAnnotator(e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="annotate-fps">{t('annotate.fps')}</label>
        <input id="annotate-fps" type="number" min={1} max={120} value={fps}
          onChange={(e) => setFps(Math.min(120, Math.max(1, Number(e.target.value) || 30)))} />
      </div>
      {problem ? <StatusMessage kind="error">{problem}</StatusMessage> : null}
    </section>
  );
}

/**
 * Mark crossings by hand to build ground truth for the evaluation. The video and the marks never leave the
 * browser: the video is played from a local object URL and the marks are saved as a file you download.
 */
export function Annotate(): ReactNode {
  const { t } = useContent();
  const [video, chooseVideo] = useObjectUrl();
  const [clip, setClip] = useState('');
  const [annotator, setAnnotator] = useState('');
  const [fps, setFps] = useState(30);
  const [line, setLine] = useState<Line>(DEFAULT_LINE);
  const [marks, setMarks] = useState<Mark[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const seekRef = useRef<((seconds: number) => void) | null>(null);

  const openMarks = (event: ChangeEvent<HTMLInputElement>): void => {
    const file = event.target.files?.[0];
    if (!file) return;
    if (file.size > MAX_MARKS_FILE_BYTES) {
      setProblem(t('annotate.badFile'));
      return;
    }
    file.text().then((text) => {
      const truth = parseTruth(text);
      if (!truth) return setProblem(t('annotate.badFile'));
      setProblem(null);
      setClip(truth.clip);
      setLine(truth.line);
      setMarks([...truth.events]);
    }, () => setProblem(t('annotate.badFile')));
  };
  const fields: SetupFields = { clip, annotator, fps, setClip, setAnnotator, setFps };
  const ready = clip.trim() !== '' && annotator.trim() !== '';
  const save = (): void => {
    const today = new Date().toISOString().slice(0, 10);
    const truth = buildTruth({ clip, line, marks, annotator, method: t('annotate.method'), today });
    saveFile(`${clip.toLowerCase().replace(SAFE_NAME, '-')}.truth.json`, `${JSON.stringify(truth, null, 2)}\n`);
  };

  return (
    <>
      <h2 id="annotate-heading" tabIndex={-1}>{t('annotate.heading')}</h2>
      <p className="muted">{t('annotate.intro')}</p>
      <SetupPanel fields={fields} onVideo={chooseVideo} onMarksFile={openMarks} problem={problem} />
      {video ? (
        <AnnotatePlayer src={video} line={line} fps={fps} seekRef={seekRef}
          onMark={(direction, time) => setMarks((m) => addMark(m, { time_ms: time, direction }))} />
      ) : (
        <p className="panel muted">{t('annotate.noVideo')}</p>
      )}
      <section className="panel" aria-labelledby="annotate-line">
        <h3 id="annotate-line">{t('annotate.line')}</h3>
        <LineFields line={line} onChange={setLine} />
      </section>
      <section className="panel" aria-labelledby="annotate-marks">
        <h3 id="annotate-marks">{t('annotate.marks')}</h3>
        <MarksTable marks={marks} onSeek={(s) => seekRef.current?.(s)}
          onRemove={(i) => setMarks((m) => removeMark(m, i))} />
        <button type="button" className="primary" disabled={!ready} onClick={save}>{t('annotate.save')}</button>
        {ready ? null : <p className="hint">{t('annotate.saveNeeds')}</p>}
      </section>
    </>
  );
}
