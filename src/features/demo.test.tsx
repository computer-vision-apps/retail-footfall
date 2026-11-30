import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { App } from '../App';
import { apiFor, json, renderApp, type Route } from '../test/helpers';

const routes = (mode: 'local' | 'demo'): Route[] => [
  { match: '/api/v1/config', respond: () => json({ mode, uploads: true, cameras: mode === 'local', maxUploadBytes: 1, cameraMaxSeconds: 600 }) },
  { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
  { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [] }) },
];

describe('Public demo', () => {
  it('[DEMO-01] warns on every page that this is a public demo', async () => {
    renderApp(<App />, apiFor(routes('demo')));
    expect(await screen.findByRole('note')).toHaveTextContent('Public demo: do not upload private video.');
  });

  it('shows no demo warning on your own computer', async () => {
    renderApp(<App />, apiFor(routes('local')));
    expect(await screen.findByRole('heading', { name: 'Overview' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Public demo/)).not.toBeInTheDocument());
  });
});
