import { describe, expect, it } from 'vitest';
import { clip, session, source, summary } from '../test/fixtures';
import { apiError, apiFor, bodyText, json, routerFetch } from '../test/helpers';
import { ApiError, createApiClient } from './client';

const line = { ax: 0.6, ay: 0.42, bx: 0.4, by: 0.98, entrySide: 'left' } as const;

describe('api client', () => {
  it('parses a valid reply', async () => {
    const api = apiFor([{ match: '/api/v1/catalog', respond: () => json({ items: [clip()], problem: null }) }]);
    expect((await api.catalog()).items[0]?.sampleId).toBe('walk');
  });

  it('turns an error body into an ApiError with the stable code and the correlation ID', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/x/summary', respond: () => apiError(404, 'not_found', 'gone') }]);
    const failure = await api.summary('x').catch((e: unknown) => e);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 404, code: 'not_found', correlationId: 'abc123' });
  });

  it('falls back to a generic error when the error body is not the standard shape', async () => {
    const api = apiFor([{ match: '/api/v1/catalog', respond: () => new Response('<html>', { status: 502 }) }]);
    await expect(api.catalog()).rejects.toMatchObject({ status: 502, code: 'http_error' });
  });

  it('reports an unreachable server as a network error', async () => {
    const api = createApiClient(() => Promise.reject(new TypeError('failed')));
    await expect(api.catalog()).rejects.toMatchObject({ status: 0, code: 'network' });
  });

  it('rethrows an abort so callers can ignore it', async () => {
    const api = createApiClient(() => Promise.reject(new DOMException('x', 'AbortError')));
    await expect(api.catalog()).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('refuses a reply that does not match the schema instead of rendering it', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/s/summary', respond: () => json({ entered: 'many' }) }]);
    await expect(api.summary('s')).rejects.toMatchObject({ code: 'invalid_response' });
  });

  it('sends JSON with the right headers and returns the ETag with a source', async () => {
    const seen: RequestInit[] = [];
    const api = apiFor([
      {
        method: 'POST',
        match: '/api/v1/sources',
        respond: (_u, init) => {
          seen.push(init);
          return json(source(), { status: 201, headers: { ETag: '"1"', 'Content-Type': 'application/json' } });
        },
      },
    ]);
    const created = await api.createSource({ name: 'Door', sampleId: 'walk', timezone: 'UTC', line });
    expect(created.etag).toBe('"1"');
    expect(new Headers(seen[0]?.headers).get('Content-Type')).toBe('application/json');
    expect(JSON.parse(bodyText(seen[0] ?? {}))).toEqual({
      name: 'Door',
      sampleId: 'walk',
      timezone: 'UTC',
      config: { line },
    });
  });

  it('sends If-Match when changing a line', async () => {
    const seen: RequestInit[] = [];
    const api = apiFor([
      {
        method: 'PATCH',
        match: '/api/v1/sources/src-1/line',
        respond: (_u, init) => {
          seen.push(init);
          return json(source({ configVersion: 2 }), { headers: { ETag: '"2"', 'Content-Type': 'application/json' } });
        },
      },
    ]);
    const changed = await api.updateLine('src-1', line, '"1"');
    expect(new Headers(seen[0]?.headers).get('If-Match')).toBe('"1"');
    expect(changed.value.configVersion).toBe(2);
  });

  it('encodes ids placed in a path', async () => {
    const calls: string[] = [];
    const api = apiFor([{ match: '/api/v1/sessions/', respond: () => json(summary()) }], calls);
    await api.summary('a/b c');
    expect(calls[0]).toBe('GET /api/v1/sessions/a%2Fb%20c/summary');
  });

  it('builds URLs for images, exports and the stream', () => {
    const api = createApiClient(routerFetch([]));
    expect(api.frameUrl('walk', 12.9)).toBe('/api/v1/catalog/walk/frame.jpg?index=12');
    expect(api.frameUrl('walk', -4)).toBe('/api/v1/catalog/walk/frame.jpg?index=0');
    expect(api.previewUrl('s', 3)).toBe('/api/v1/sessions/s/preview.jpg?t=3');
    expect(api.exportUrl('s')).toBe('/api/v1/sessions/s/export.csv');
    expect(api.streamUrl('s')).toBe('/api/v1/sessions/s/stream');
  });

  it('covers the session and list calls', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [session()] }) },
      { method: 'POST', match: '/api/v1/sessions/ses-1/stop', respond: () => json(session({ status: 'STOPPED' })) },
      { method: 'POST', match: '/api/v1/sessions/ses-1/resume', respond: () => json(session({ status: 'RUNNING' })) },
      { method: 'POST', match: '/api/v1/sessions', respond: () => json(session({ status: 'RUNNING' })) },
      { method: 'DELETE', match: '/api/v1/sessions/ses-1', respond: () => new Response(null, { status: 204 }) },
      { method: 'DELETE', match: '/api/v1/sources/src-1', respond: () => new Response(null, { status: 204 }) },
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
      { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
    ]);
    expect(await api.listSessions()).toHaveLength(1);
    expect((await api.stopSession('ses-1')).status).toBe('STOPPED');
    expect((await api.resumeSession('ses-1')).status).toBe('RUNNING');
    expect((await api.startSession({ sourceId: 'src-1', initialOccupancy: 0, detector: 'motion', speed: 4 })).status).toBe(
      'RUNNING',
    );
    await expect(api.deleteSession('ses-1')).resolves.toBeUndefined();
    await expect(api.deleteSource('src-1')).resolves.toBeUndefined();
    expect(await api.listSources()).toHaveLength(1);
    expect((await api.getSource('src-1')).etag).toBe('"1"');
  });

  it('covers events, timeline, adjustments, evaluation and results', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions/s/events', respond: () => json({ items: [], nextCursor: null }) },
      { match: '/api/v1/sessions/s/timeline', respond: () => json({ bucketSeconds: 10, buckets: [] }) },
      {
        method: 'POST',
        match: '/api/v1/sessions/s/adjustments',
        respond: () => json({ adjustmentId: 'a', amount: -1, reason: 'r', actor: 'local', at: '2026-11-10T12:00:00Z' }),
      },
      { match: '/api/v1/sessions/s/adjustments', respond: () => json({ items: [] }) },
      { match: '/api/v1/sessions/s/evaluation', respond: () => json({ available: false }) },
      { match: '/api/v1/evaluation/results', respond: () => apiError(404, 'not_available') },
    ]);
    expect((await api.events('s')).items).toEqual([]);
    expect((await api.timeline('s', 10)).bucketSeconds).toBe(10);
    expect((await api.addAdjustment('s', -1, 'r')).amount).toBe(-1);
    expect(await api.listAdjustments('s')).toEqual([]);
    expect(await api.evaluation('s')).toEqual({ available: false });
    await expect(api.results()).rejects.toMatchObject({ code: 'not_available' });
  });
});
