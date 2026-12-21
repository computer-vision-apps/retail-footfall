import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { clip } from '../../test/fixtures';
import { apiError, apiFor, json, renderApp, type Route } from '../../test/helpers';
import { Calibration } from './Calibration';
import { nameFromFile } from './UploadPanel';

const config = (over: Record<string, unknown> = {}) => ({
  mode: 'local', uploads: true, cameras: true, maxUploadBytes: 200_000_000, maxUploadSeconds: 1800,
  cameraMaxSeconds: 600, demoRetentionMinutes: null, ...over,
});

function routes(extra: Route[], server = config()): Route[] {
  return [
    ...extra,
    { match: '/api/v1/config', respond: () => json(server) },
    { match: '/api/v1/catalog', respond: () => json({ items: [clip()], problem: null }) },
    { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
  ];
}

const video = (name = 'Front door.mp4') => new File(['x'], name, { type: 'video/mp4' });

describe('Use your own video', () => {
  it('[UP-01] uploads the chosen file under the name you give it', async () => {
    const calls: string[] = [];
    let sent: BodyInit | null | undefined;
    const uploaded = clip({ sampleId: 'upload_abc', kind: 'upload', title: 'Shop door' });
    const api = apiFor(routes([
      { method: 'POST', match: '/api/v1/uploads', respond: (_url, init) => { sent = init.body; return json(uploaded, { status: 201 }); } },
    ]), calls);
    renderApp(<Calibration onNavigate={() => undefined} />, api);
    const button = await screen.findByRole('button', { name: 'Upload video' });
    expect(button).toBeDisabled();
    await userEvent.upload(screen.getByLabelText('Video file'), video());
    expect(screen.getByLabelText('Name shown in the clip list')).toHaveValue('Front door');
    await userEvent.clear(screen.getByLabelText('Name shown in the clip list'));
    await userEvent.type(screen.getByLabelText('Name shown in the clip list'), 'Shop door');
    await userEvent.click(button);
    await waitFor(() => expect(calls).toContain('POST /api/v1/uploads?name=Shop%20door'));
    expect(sent).toBeInstanceOf(File);
  });

  it('[UP-02] explains a refused upload', async () => {
    const api = apiFor(routes([
      { method: 'POST', match: '/api/v1/uploads', respond: () => apiError(422, 'invalid_media') },
    ]));
    renderApp(<Calibration onNavigate={() => undefined} />, api);
    await userEvent.upload(await screen.findByLabelText('Video file'), video());
    await userEvent.click(screen.getByRole('button', { name: 'Upload video' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('keeps a file above the advertised limit from being sent', async () => {
    const calls: string[] = [];
    renderApp(<Calibration onNavigate={() => undefined} />, apiFor(routes([], config({ maxUploadBytes: 1 })), calls));
    const oversized = new File(['too large'], 'door.mp4', { type: 'video/mp4' });
    await userEvent.upload(await screen.findByLabelText('Video file'), oversized);
    expect(screen.getByRole('alert')).toHaveTextContent(/Choose a video no larger/);
    expect(screen.getByRole('button', { name: 'Upload video' })).toBeDisabled();
    expect(calls.some((call) => call.startsWith('POST'))).toBe(false);
  });

  it('makes a clean label from a file name', () => {
    expect(nameFromFile(new File([''], 'a/b\\door.final.mp4'))).toBe('a b door.final');
    expect(nameFromFile(new File([''], '.mp4'))).toBe('Video');
  });
});

describe('Count from a camera', () => {
  it('[CAM-01] switches nothing on until the notice is accepted, then adds the camera', async () => {
    const calls: string[] = [];
    const camera = clip({ sampleId: 'camera_1', kind: 'sample', title: 'Camera 1 (live)' });
    const api = apiFor(routes([
      { method: 'POST', match: '/api/v1/cameras', respond: () => json(camera, { status: 201 }) },
    ]), calls);
    renderApp(<Calibration onNavigate={() => undefined} />, api);
    const button = await screen.findByRole('button', { name: 'Use this camera' });
    expect(screen.getByText(/stops by itself after 10 minutes/)).toBeInTheDocument();
    expect(button).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText('Camera'), '1');
    await userEvent.click(screen.getByLabelText('I have read this and want to switch the camera on'));
    await userEvent.click(button);
    await waitFor(() => expect(calls).toContain('POST /api/v1/cameras'));
    expect(calls.filter((c) => c.startsWith('POST'))).toHaveLength(1);
  });

  it('[CAM-02] offers neither uploads nor cameras when the server turns them off', async () => {
    renderApp(<Calibration onNavigate={() => undefined} />, apiFor(routes([], config({ uploads: false, cameras: false }))));
    expect(await screen.findByRole('heading', { name: 'Calibration' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Upload video' })).not.toBeInTheDocument());
    expect(screen.queryByRole('button', { name: 'Use this camera' })).not.toBeInTheDocument();
  });

  it('shows why a camera could not be used', async () => {
    const api = apiFor(routes([
      { method: 'POST', match: '/api/v1/cameras', respond: () => apiError(422, 'invalid_media') },
    ]));
    renderApp(<Calibration onNavigate={() => undefined} />, api);
    await userEvent.click(await screen.findByLabelText('I have read this and want to switch the camera on'));
    await userEvent.click(screen.getByRole('button', { name: 'Use this camera' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});
