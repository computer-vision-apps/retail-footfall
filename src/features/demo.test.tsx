import { fireEvent, screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import { clip, session, source } from '../test/fixtures';
import { apiError, apiFor, json, renderApp, type Route } from '../test/helpers';
import { DemoStart } from './overview/DemoStart';

const routes = (mode: 'local' | 'demo'): Route[] => [
  { match: '/api/v1/config', respond: () => json({
    mode, uploads: true, cameras: mode === 'local', maxUploadBytes: 1, maxUploadSeconds: 1800,
    cameraMaxSeconds: 600, demoRetentionMinutes: mode === 'demo' ? 30 : null,
  }) },
  { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
  { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [] }) },
];

describe('Public demo', () => {
  it('keeps the notice neutral during loading and a failed first read, then recovers on retry', async () => {
    let reads = 0;
    const [policy, ...other] = routes('demo');
    if (!policy) throw new Error('missing policy fixture');
    const api = apiFor([
      { ...policy, respond: (url, init) => ++reads === 1 ? apiError(503, 'network') : policy.respond(url, init) },
      ...other,
    ]);
    renderApp(<App />, api);
    expect(screen.getByText(/Checking server settings/)).toBeInTheDocument();
    expect(await screen.findByText(/Server settings could not be verified/)).toBeInTheDocument();
    expect(screen.queryByRole('note')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry server settings' }));
    expect(await screen.findByRole('note')).toHaveTextContent(/Public demo/);
  });

  it('[DEMO-01] warns on every page that this is a public demo', async () => {
    renderApp(<App />, apiFor(routes('demo')));
    expect(await screen.findByRole('note')).toHaveTextContent(/Public demo\. Do not upload private video.*30 minutes/);
  });

  it('shows no demo warning on your own computer', async () => {
    renderApp(<App />, apiFor(routes('local')));
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Public demo/)).not.toBeInTheDocument());
  });
});

it.each(['local', 'demo'] as const)('rechecks the policy before counting from a saved camera (%s)', async (mode) => {
  const [local] = routes('local');
  const [latest] = routes(mode);
  if (!local || !latest) throw new Error('missing policy fixture');
  let reads = 0;
  const calls: string[] = [];
  const saved = source({ kind: 'camera', sampleId: 'camera_0' });
  const api = apiFor([
    { ...local, respond: (url, init) => (++reads === 1 ? local : latest).respond(url, init) },
    { match: '/api/v1/sources?', respond: () => json({ items: [saved], nextCursor: null }) },
    { match: '/api/v1/sessions?', respond: () => json({ items: [] }) },
    { method: 'POST', match: '/api/v1/sessions', respond: () => apiError(422, 'invalid_media') },
  ], calls);
  renderApp(<App />, api);
  const start = await screen.findByRole('button', { name: 'Start counting' });
  expect(screen.getByText(/switches it on to take one still picture/)).toBeInTheDocument();
  fireEvent.click(start);
  if (mode === 'demo') {
    expect(await screen.findByRole('note')).toHaveTextContent(/Public demo/);
    expect(start).not.toBeInTheDocument();
    expect(calls).not.toContain('POST /api/v1/sessions');
  } else {
    await waitFor(() => expect(calls).toContain('POST /api/v1/sessions'));
  }
});

describe('Starting the sample demo', () => {
  const saved = source({ sampleId: 'clear_single' });
  const sample = clip({ sampleId: saved.sampleId, suggestedLine: saved.config.line });

  it('reuses the source and its accepted run after a lost response', async () => {
    const calls: string[] = [];
    let created = false;
    let accepted = false;
    renderApp(<DemoStart clip={sample} />, apiFor([
      { match: '/api/v1/sources?', respond: () => json({ items: created ? [saved] : [], nextCursor: null }) },
      { method: 'POST', match: '/api/v1/sources', respond: () => { created = true; return json(saved); } },
      { match: '/api/v1/sessions?', respond: () => json({ items: accepted ? [session()] : [] }) },
      { method: 'POST', match: '/api/v1/sessions', respond: () => { accepted = true; return apiError(503, 'network'); } },
    ], calls));
    const start = screen.getByRole('button', { name: 'Try demo' });
    fireEvent.click(start);
    expect(start).toBeDisabled();
    fireEvent.click(start);
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not be reached');
    fireEvent.click(start);
    await waitFor(() => expect(start).toBeEnabled());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(calls.filter((request) => request.startsWith('POST'))).toEqual(['POST /api/v1/sources', 'POST /api/v1/sessions']);
  });

  it('keeps setup available when the sample or its preset is missing', () => {
    const view = renderApp(<DemoStart clip={{ ...sample, suggestedLine: null }} />, apiFor([]));
    expect(screen.queryByRole('button', { name: 'Try demo' })).not.toBeInTheDocument();
    view.unmount();
    renderApp(<DemoStart clip={{ ...sample, available: false }} />, apiFor([]));
    expect(screen.queryByRole('button', { name: 'Try demo' })).not.toBeInTheDocument();
  });
});
