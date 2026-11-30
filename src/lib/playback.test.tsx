import { act, fireEvent, render, screen } from '@testing-library/react';
import { useEffect, useRef, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { VideoStage } from '../components/VideoStage';
import { drawDoorLine } from './overlay';
import { usePlayback, type Playback } from './usePlayback';

function fakeContext(): CanvasRenderingContext2D {
  const calls: string[] = [];
  const record = (name: string) => vi.fn(() => calls.push(name));
  return {
    calls,
    clearRect: record('clearRect'),
    beginPath: record('beginPath'),
    moveTo: record('moveTo'),
    lineTo: record('lineTo'),
    stroke: record('stroke'),
    fillText: record('fillText'),
  } as unknown as CanvasRenderingContext2D;
}

describe('drawDoorLine', () => {
  it('draws the line and an arrow into the store with its label', () => {
    const context = fakeContext();
    drawDoorLine(context, { ax: 0, ay: 0.5, bx: 1, by: 0.5, entrySide: 'right' }, { width: 200, height: 100 }, 'IN');
    expect(context.moveTo).toHaveBeenCalledWith(0, 50);
    expect(context.lineTo).toHaveBeenCalledWith(200, 50);
    // entry side right of a left-to-right line is below it on screen: the arrow points down
    expect(context.lineTo).toHaveBeenLastCalledWith(100, 56);
    expect(context.fillText).toHaveBeenCalledWith('IN', 104, 56);
  });
});

const holder: { current: Playback | null } = { current: null };

function Harness({ fps, draw }: { readonly fps: number; readonly draw?: () => void }): ReactNode {
  const ref = useRef<HTMLVideoElement | null>(null);
  const playback = usePlayback(ref, fps, 'clip.mp4');
  useEffect(() => {
    holder.current = playback;
  });
  return <VideoStage src="clip.mp4" label="clip" videoRef={ref} draw={draw ?? (() => undefined)} width={320} height={180} />;
}

describe('usePlayback and VideoStage', () => {
  let context: CanvasRenderingContext2D;
  beforeEach(() => {
    context = fakeContext();
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => context);
    HTMLMediaElement.prototype.pause = vi.fn();
    HTMLMediaElement.prototype.play = vi.fn(() => Promise.reject(new Error('blocked')));
  });
  afterEach(() => {
    vi.restoreAllMocks();
    holder.current = null;
  });

  const video = (): HTMLVideoElement => screen.getByLabelText('clip');

  it('mirrors the video state and redraws the overlay on every change', async () => {
    const draw = vi.fn();
    render(<Harness fps={25} draw={draw} />);
    expect(draw).toHaveBeenCalled();
    Object.defineProperty(video(), 'duration', { value: 12, configurable: true });
    Object.defineProperty(video(), 'paused', { value: false, configurable: true });
    fireEvent(video(), new Event('loadedmetadata'));
    expect(holder.current?.duration).toBe(12);
    expect(holder.current?.playing).toBe(true);
    act(() => holder.current?.toggle()); // playing, so it pauses
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();
    const before = draw.mock.calls.length;
    fireEvent(video(), new Event('seeked'));
    await vi.waitFor(() => expect(draw.mock.calls.length).toBeGreaterThan(before)); // painted on the next frame
  });

  it('steps by whole frames, clamps seeks to the clip and falls back to 30 fps', () => {
    render(<Harness fps={0} />);
    Object.defineProperty(video(), 'duration', { value: 2, configurable: true });
    act(() => holder.current?.seek(5));
    expect(video().currentTime).toBe(2);
    act(() => holder.current?.seek(-1));
    expect(video().currentTime).toBe(0);
    act(() => holder.current?.step(3));
    expect(video().currentTime).toBeCloseTo(0.1);
  });

  it('shows a refused play as paused', async () => {
    render(<Harness fps={25} />);
    await act(async () => {
      holder.current?.toggle();
      await Promise.resolve();
    });
    expect(holder.current?.playing).toBe(false);
  });

  it('keeps working without a 2D canvas', async () => {
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => null);
    const draw = vi.fn();
    render(<Harness fps={25} draw={draw} />);
    fireEvent(video(), new Event('seeked'));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(draw).not.toHaveBeenCalled();
  });
});
