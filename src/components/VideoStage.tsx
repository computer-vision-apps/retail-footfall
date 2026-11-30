import { useEffect, useRef, type ReactNode, type RefObject } from 'react';

export interface StageSize {
  readonly width: number;
  readonly height: number;
}

export type DrawOverlay = (context: CanvasRenderingContext2D, seconds: number, size: StageSize) => void;

interface Props {
  readonly src: string;
  readonly label: string;
  readonly videoRef: RefObject<HTMLVideoElement | null>;
  readonly draw: DrawOverlay;
  readonly width: number;
  readonly height: number;
  /** Called when the browser cannot load or play the video. */
  readonly onError?: () => void;
}

/**
 * A video with a canvas drawn on top of it. The canvas is redrawn on every animation frame while the video plays,
 * and after every seek or step while it is paused. The canvas is decoration for sighted users; the same
 * information is available as text next to the player.
 */
export function VideoStage({ src, label, videoRef, draw, width, height, onError }: Props): ReactNode {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawRef = useRef(draw);

  useEffect(() => {
    const video = videoRef.current;
    const canvas = canvasRef.current;
    if (!video || !canvas) return undefined;
    let handle = 0;
    const paint = (): void => {
      const context = canvas.getContext('2d');
      if (!context) return; // no 2D canvas (for example in a test DOM): the text alternatives still work
      context.clearRect(0, 0, canvas.width, canvas.height);
      drawRef.current(context, video.currentTime, { width: canvas.width, height: canvas.height });
    };
    const loop = (): void => {
      paint();
      if (!video.paused && !video.ended) handle = requestAnimationFrame(loop);
    };
    const start = (): void => {
      cancelAnimationFrame(handle);
      handle = requestAnimationFrame(loop);
    };
    const events = ['play', 'seeked', 'loadeddata', 'pause', 'timeupdate'] as const;
    for (const name of events) video.addEventListener(name, start);
    start();
    return () => {
      cancelAnimationFrame(handle);
      for (const name of events) video.removeEventListener(name, start);
    };
  }, [videoRef, src]);

  useEffect(() => {
    drawRef.current = draw;
    const video = videoRef.current;
    const canvas = canvasRef.current;
    const context = canvas?.getContext('2d');
    if (video && canvas && context) {
      context.clearRect(0, 0, canvas.width, canvas.height);
      draw(context, video.currentTime, { width: canvas.width, height: canvas.height });
    }
  }, [draw, videoRef]);

  return (
    <div className="stage" style={{ aspectRatio: `${width} / ${height}` }}>
      <video ref={videoRef} src={src} aria-label={label} muted playsInline preload="auto" onError={onError} />
      <canvas ref={canvasRef} width={width} height={height} aria-hidden="true" />
    </div>
  );
}
