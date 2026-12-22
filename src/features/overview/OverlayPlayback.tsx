import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Line, Timing, TrackTimeline } from '../../api/schemas';
import { PlaybackControls } from '../../components/PlaybackControls';
import { StatusMessage } from '../../components/StatusMessage';
import { TableScroll } from '../../components/TableScroll';
import { VideoStage, type DrawOverlay } from '../../components/VideoStage';
import { useContent } from '../../content/context';
import { formatMediaTime } from '../../lib/time';
import { drawTracks, indexTimeline, type IndexedTimeline } from '../../lib/trackOverlay';
import { usePlayback } from '../../lib/usePlayback';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly sampleId: string;
  readonly line: Line;
  /** How long the run took per frame, so playback is never mistaken for the detection speed. */
  readonly timing?: Timing | null;
}

const prefersLessMotion = (): boolean =>
  typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

interface TableProps {
  readonly timeline: IndexedTimeline;
  readonly onSeek: (seconds: number) => void;
}

function CrossingsTable({ timeline, onSeek }: TableProps): ReactNode {
  const { t } = useContent();
  if (timeline.events.length === 0) return <p className="muted">{t('overlay.noCrossings')}</p>;
  const caption = t('overlay.tableCaption', { count: timeline.events.length });
  return (
    <TableScroll label={caption}>
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">{t('events.time')}</th>
            <th scope="col">{t('events.direction')}</th>
            <th scope="col">{t('overlay.track')}</th>
            <th scope="col">{t('annotate.col.actions')}</th>
          </tr>
        </thead>
        <tbody>
          {timeline.events.map((e) => (
            <tr key={`${e.frame}-${e.track}-${e.direction}`}>
              <td className="mono">{formatMediaTime(e.frame / timeline.fps)}</td>
              <td>{t(e.direction === 'IN' ? 'events.in' : 'events.out')}</td>
              <td>#{e.track}</td>
              <td><button type="button" onClick={() => onSeek(e.frame / timeline.fps)}>{t('annotate.goTo')}</button></td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** The browser's own copy of a clip uploaded from this tab, unless it cannot play that file's codec. */
function usePlayableSource(api: ApiClient, sampleId: string): { src: string; onError: (() => void) | undefined } {
  const { localVideos } = useApp();
  const [localFailed, setLocalFailed] = useState(false);
  const local = localFailed ? undefined : localVideos.get(sampleId);
  return { src: local ?? api.videoUrl(sampleId), onError: local ? () => setLocalFailed(true) : undefined };
}

/**
 * After a run: the clip plays with what the counter saw drawn on top (boxes, short-lived track numbers, trails,
 * the line and a flash on each count). The browser plays its own copy of an uploaded clip when it has one.
 */
function ReadyPlayback({ api, sampleId, line, timing, tracks }: Omit<Props, 'sessionId'> & {
  readonly tracks: TrackTimeline;
}): ReactNode {
  const { t, formatNumber } = useContent();
  const timeline = useMemo(() => indexTimeline(tracks), [tracks]);
  const { src, onError } = usePlayableSource(api, sampleId);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const mediaSource = attempt ? `${src}?retry=${attempt}` : src;
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(videoRef, timeline.fps, mediaSource);
  const [showTracks, setShowTracks] = useState(true);
  const runLine = tracks.line ?? line;
  const draw = useCallback<DrawOverlay>((context, seconds, stage) => {
    const text = { in: t('overlay.in'), out: t('overlay.out') };
    drawTracks(context, timeline, seconds, {
      size: stage, line: runLine, showTracks, reducedMotion: prefersLessMotion(), text,
    });
  }, [timeline, runLine, showTracks, t]);

  const { width, height } = tracks;
  const retry = (): void => {
    setFailed(false);
    setAttempt((previous) => previous + 1);
  };
  return (
    <div>
      <VideoStage src={mediaSource} label={t('overlay.video')} videoRef={videoRef} draw={draw} width={width} height={height}
        onError={onError ?? (() => setFailed(true))} />
      {failed ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: retry }}>
          {t('overlay.playbackFailed')}
        </StatusMessage>
      ) : null}
      <PlaybackControls playback={playback} idPrefix="overlay" failed={failed}>
        <span className="check">
          <input id="overlay-toggle" type="checkbox" checked={showTracks} onChange={(e) => setShowTracks(e.target.checked)} />
          <label htmlFor="overlay-toggle">{t('overlay.toggle')}</label>
        </span>
      </PlaybackControls>
      {tracks.truncated ? <p className="hint">{t('overlay.truncated')}</p> : null}
      {timing ? (
        <p className="hint">
          {t('overlay.timing', {
            median: Math.round(timing.p50),
            width: formatNumber(timing.frameSize.width),
            height: formatNumber(timing.frameSize.height),
          })}
        </p>
      ) : null}
      <CrossingsTable timeline={timeline} onSeek={playback.seek} />
    </div>
  );
}

export function OverlayPlayback({ api, sessionId, ...props }: Props): ReactNode {
  const { t } = useContent();
  const tracks = useResource((signal) => api.tracks(sessionId, signal), `tracks:${sessionId}`);
  if (tracks.error) return <p className="muted">{t('overlay.unavailable')}</p>;
  if (!tracks.data) return <p className="muted">{t('common.loading')}</p>;
  return <ReadyPlayback key={sessionId} api={api} tracks={tracks.data} {...props} />;
}
