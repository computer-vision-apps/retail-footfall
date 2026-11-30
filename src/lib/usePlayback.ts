import { useCallback, useEffect, useState, type RefObject } from 'react';

export const RATES = [0.25, 0.5, 1, 2] as const;

export interface Playback {
  readonly playing: boolean;
  readonly time: number;
  readonly duration: number;
  readonly rate: number;
  readonly toggle: () => void;
  /** Pause and move by whole frames (negative steps go back). */
  readonly step: (frames: number) => void;
  readonly seek: (seconds: number) => void;
  readonly setRate: (rate: number) => void;
}

/** Play, pause, frame stepping and speed for a <video>, with its state mirrored into React. */
export function usePlayback(videoRef: RefObject<HTMLVideoElement | null>, fps: number, src: string): Playback {
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [rate, setRateState] = useState(1);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return undefined;
    const sync = (): void => {
      setPlaying(!video.paused && !video.ended);
      setTime(video.currentTime);
      setDuration(Number.isFinite(video.duration) ? video.duration : 0);
    };
    const events = ['play', 'pause', 'ended', 'timeupdate', 'seeked', 'loadedmetadata'] as const;
    for (const name of events) video.addEventListener(name, sync);
    return () => {
      for (const name of events) video.removeEventListener(name, sync);
    };
  }, [videoRef, src]);

  const toggle = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused || video.ended) {
      Promise.resolve(video.play()).catch(() => setPlaying(false)); // a refused play leaves the video paused
    } else {
      video.pause();
    }
  }, [videoRef]);

  const seek = useCallback(
    (seconds: number) => {
      const video = videoRef.current;
      if (!video) return;
      const end = Number.isFinite(video.duration) ? video.duration : seconds;
      video.currentTime = Math.min(Math.max(seconds, 0), end);
      setTime(video.currentTime);
    },
    [videoRef],
  );

  const step = useCallback(
    (frames: number) => {
      const video = videoRef.current;
      if (!video) return;
      video.pause();
      seek(video.currentTime + frames / (fps > 0 ? fps : 30));
    },
    [videoRef, fps, seek],
  );

  const setRate = useCallback(
    (next: number) => {
      setRateState(next);
      if (videoRef.current) videoRef.current.playbackRate = next;
    },
    [videoRef],
  );

  return { playing, time, duration, rate, toggle, step, seek, setRate };
}
