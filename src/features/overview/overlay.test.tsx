import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, type ReactNode } from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { apiError, apiFor, json, renderApp } from '../../test/helpers';
import { useApp } from '../../state/AppContext';
import { OverlayPlayback } from './OverlayPlayback';

const timeline = {
  scale: 10000, width: 640, height: 360, fps: 12, stride: 1, complete: true, truncated: true,
  frames: [[24, [[5, 1000, 2000, 1500, 6000]]]],
  events: [{ frame: 24, direction: 'OUT', track: 5 }],
};
const line = { ax: 0.6, ay: 0.42, bx: 0.4, by: 0.98, entrySide: 'left' as const };

function Remember({ children }: { readonly children: ReactNode }): ReactNode {
  const { rememberVideo } = useApp();
  useEffect(() => rememberVideo('upload_x', new File(['x'], 'door.mp4', { type: 'video/mp4' })), [rememberVideo]);
  return children;
}

describe('Overlay playback', () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:local-copy');
    HTMLMediaElement.prototype.pause = vi.fn();
  });

  it('[OV-15] plays the served clip with the overlay, lists every count and jumps to one', async () => {
    renderApp(<OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json(timeline) }])}
      sessionId="s1" sampleId="walk" line={line} />, apiFor([]));
    const video = await screen.findByLabelText(/The clip, with each tracked person/);
    expect(video).toHaveAttribute('src', '/api/v1/catalog/walk/video');
    expect(screen.getByText(/only its first part has an overlay/)).toBeInTheDocument();
    const table = screen.getByRole('table', { name: /1 counted crossing/ });
    expect(within(table).getByText('Exited')).toBeInTheDocument();
    await userEvent.click(within(table).getByRole('button', { name: 'Go to' }));
    expect((video as HTMLVideoElement).currentTime).toBe(2);
    const toggle = screen.getByLabelText('Show boxes, track numbers and paths');
    await userEvent.click(toggle);
    expect(toggle).not.toBeChecked();
  });

  it('plays the browser\'s own copy of a clip uploaded from this tab', async () => {
    renderApp(
      <Remember>
        <OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json(timeline) }])}
          sessionId="s1" sampleId="upload_x" line={line} />
      </Remember>,
      apiFor([]),
    );
    const video = await screen.findByLabelText(/The clip, with each tracked person/);
    expect(video).toHaveAttribute('src', 'blob:local-copy');
    fireEvent.error(video); // this browser cannot play the file: fall back to the server's playable copy
    expect(video).toHaveAttribute('src', '/api/v1/catalog/upload_x/video');
  });

  it('says when the overlay is no longer held, and when nothing was counted', async () => {
    const { unmount } = renderApp(<OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks',
      respond: () => apiError(404, 'no_timeline') }])} sessionId="s1" sampleId="walk" line={line} />, apiFor([]));
    expect(await screen.findByText(/no longer in memory/)).toBeInTheDocument();
    unmount();
    renderApp(<OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks',
      respond: () => json({ ...timeline, events: [], truncated: false }) }])} sessionId="s1" sampleId="walk"
      line={line} />, apiFor([]));
    expect(await screen.findByText('No crossings were counted in this run.')).toBeInTheDocument();
  });

  it('says the video is being prepared until it can play, and not after it failed', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json({ ...timeline, line }) }]);
    renderApp(<OverlayPlayback api={api} sessionId="s1" sampleId="walk" line={line} />, api);
    const video = await screen.findByLabelText(/The clip, with each tracked person/);
    expect(screen.getByRole('status')).toHaveTextContent('Preparing the video');
    fireEvent.error(video);
    expect(screen.queryByText(/Preparing the video/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByRole('status')).toHaveTextContent('Preparing the video');
    Object.defineProperty(video, 'duration', { value: 50, configurable: true });
    fireEvent.loadedMetadata(video);
    expect(screen.queryByText(/Preparing the video/)).not.toBeInTheDocument();
    expect(screen.getByText('0.00 s of 50.00 s')).toBeVisible();
  });

  it('can retry server playback and keeps the crossing table available', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json({ ...timeline, line }) }]);
    renderApp(<OverlayPlayback api={api} sessionId="s1" sampleId="walk" line={line} />, api);
    const video = await screen.findByLabelText(/The clip, with each tracked person/);
    fireEvent.error(video);
    expect(screen.getByRole('alert')).toHaveTextContent('The video could not be played');
    expect(screen.getByRole('table', { name: /1 counted crossing/ })).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(video).toHaveAttribute('src', '/api/v1/catalog/walk/video?retry=1');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});

describe('Overlay playback timing', () => {
  beforeEach(() => {
    HTMLMediaElement.prototype.pause = vi.fn();
  });
  const timing = {
    unit: 'milliseconds per analysed frame', covers: 'detection, tracking and counting', p50: 112, p95: 133,
    frameSize: { width: 1280, height: 720 }, detectorInput: { width: 640, height: 640 }, threads: 4,
  };

  it('[OV-17] says playback replays stored boxes, so its smoothness is not the detection speed', async () => {
    renderApp(<OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json(timeline) }])}
      sessionId="s1" sampleId="walk" line={line} timing={timing} />, apiFor([]));
    expect(await screen.findByText(/replays the boxes stored by the run and runs no detector/)).toBeInTheDocument();
    expect(screen.getByText(/112 ms per analysed frame/)).toBeInTheDocument();
    expect(screen.getByText(/1,?280 × 720 frames/)).toBeInTheDocument();
  });

  it('says nothing about timing when the run has none', async () => {
    renderApp(<OverlayPlayback api={apiFor([{ match: '/api/v1/sessions/s1/tracks', respond: () => json(timeline) }])}
      sessionId="s1" sampleId="walk" line={line} timing={null} />, apiFor([]));
    await screen.findByLabelText(/The clip, with each tracked person/);
    expect(screen.queryByText(/runs no detector/)).not.toBeInTheDocument();
  });
});
