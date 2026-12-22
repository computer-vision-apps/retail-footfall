import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import type { Line } from '../../api/schemas';
import { PlaybackControls } from '../../components/PlaybackControls';
import { VideoStage, type DrawOverlay } from '../../components/VideoStage';
import { useContent } from '../../content/context';
import { drawDoorLine } from '../../lib/overlay';
import { usePlayback } from '../../lib/usePlayback';
import { keyCommand, toMilliseconds, type Direction } from './marks';

interface Props {
  readonly src: string;
  readonly line: Line;
  readonly fps: number;
  readonly onMark: (direction: Direction, timeMs: number) => void;
  /** Set by the parent so the marks table can move the video. */
  readonly seekRef: { current: ((seconds: number) => void) | null };
}

/** The chosen video with the line drawn on it, frame stepping, and IN/OUT marking from buttons or keys. */
export function AnnotatePlayer({ src, line, fps, onMark, seekRef }: Props): ReactNode {
  const { t } = useContent();
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(videoRef, fps, src);
  const [announcement, setAnnouncement] = useState('');
  const [failed, setFailed] = useState(false);
  const { seek } = playback;
  useEffect(() => {
    seekRef.current = seek;
  }, [seekRef, seek]);
  const draw = useCallback<DrawOverlay>(
    (context, _seconds, size) => drawDoorLine(context, line, size, t('overlay.in')),
    [line, t],
  );
  const mark = (direction: Direction): void => {
    const time = videoRef.current?.currentTime ?? playback.time;
    onMark(direction, toMilliseconds(time));
    setAnnouncement(t('annotate.marked', { direction, value: time.toFixed(2) }));
  };
  const onKeyDown = (event: KeyboardEvent): void => {
    const command = keyCommand(event.key);
    if (command === null || event.target instanceof HTMLSelectElement) return;
    event.preventDefault();
    if (command === 'toggle') playback.toggle();
    else if (command === 'back') playback.step(-1);
    else if (command === 'forward') playback.step(1);
    else mark(command === 'in' ? 'IN' : 'OUT');
  };
  return (
    // The player is a focusable group with documented keyboard shortcuts (see annotate.keys).
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <div className="player" role="group" aria-label={t('annotate.player')} aria-describedby="annotate-keys"
      // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0} onKeyDown={onKeyDown}>
      <VideoStage src={src} label={t('annotate.video')} videoRef={videoRef} draw={draw} width={1280} height={720}
        onError={() => setFailed(true)} />
      <PlaybackControls playback={playback} idPrefix="annotate" failed={failed}>
        <button type="button" onClick={() => mark('IN')}>{t('annotate.markIn')}</button>
        <button type="button" onClick={() => mark('OUT')}>{t('annotate.markOut')}</button>
      </PlaybackControls>
      <p id="annotate-keys" className="hint">{t('annotate.keys')}</p>
      <p className="visually-hidden" aria-live="polite">{announcement}</p>
    </div>
  );
}
