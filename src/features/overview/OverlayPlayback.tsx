import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Line, Timing } from '../../api/schemas';
import { PlaybackControls } from '../../components/PlaybackControls';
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
export function OverlayPlayback({ api, sessionId, sampleId, line, timing = null }: Props): ReactNode {
  const { t, formatNumber } = useContent();
  const tracks = useResource((signal) => api.tracks(sessionId, signal), `tracks:${sessionId}`);
  const timeline = useMemo(() => (tracks.data ? indexTimeline(tracks.data) : null), [tracks.data]);
  const { src, onError } = usePlayableSource(api, sampleId);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(videoRef, timeline?.fps ?? 30, src);
  const [showTracks, setShowTracks] = useState(true);
  const draw = useCallback<DrawOverlay>((context, seconds, stage) => {
    if (timeline === null) return;
    const text = { in: t('overlay.in'), out: t('overlay.out') };
    drawTracks(context, timeline, seconds, { size: stage, line, showTracks, reducedMotion: prefersLessMotion(), text });
  }, [timeline, line, showTracks, t]);

  if (tracks.error) return <p className="muted">{t('overlay.unavailable')}</p>;
  if (timeline === null || !tracks.data) return <p className="muted">{t('common.loading')}</p>;
  const { width, height } = tracks.data;
  return (
    <div>
      <VideoStage src={src} label={t('overlay.video')} videoRef={videoRef} draw={draw} width={width} height={height}
        onError={onError} />
      <PlaybackControls playback={playback} idPrefix="overlay">
        <span className="check">
          <input id="overlay-toggle" type="checkbox" checked={showTracks} onChange={(e) => setShowTracks(e.target.checked)} />
          <label htmlFor="overlay-toggle">{t('overlay.toggle')}</label>
        </span>
      </PlaybackControls>
      {tracks.data?.truncated ? <p className="hint">{t('overlay.truncated')}</p> : null}
      {timing === null ? null : (
        <p className="hint">
          {t('overlay.timing', {
            median: Math.round(timing.p50),
            width: formatNumber(timing.frameSize.width),
            height: formatNumber(timing.frameSize.height),
          })}
        </p>
      )}
      <CrossingsTable timeline={timeline} onSeek={playback.seek} />
    </div>
  );
}
