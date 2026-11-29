import { render } from '@testing-library/react';
import type { ReactElement } from 'react';
import { createApiClient, type ApiClient } from '../api/client';
import { ContentProvider } from '../content/ContentProvider';
import bundled from '../../public/retail-footfall.model.json';
import { AppProvider } from '../state/AppContext';

export interface Route {
  readonly method?: string;
  readonly match: string | RegExp;
  readonly respond: (url: string, init: RequestInit) => Response | Promise<Response>;
}

/** The text of a request body (tests only send JSON strings). */
export const bodyText = (init: RequestInit): string => (typeof init.body === 'string' ? init.body : '');

export const json = (body: unknown, init: ResponseInit = {}): Response =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' }, ...init });

export const apiError = (status: number, code: string, message = 'x'): Response =>
  json({ error: { code, message, correlationId: 'abc123' } }, { status });

/** A fetch that answers from a route table, so the real API client and its schemas run in every test. */
export function routerFetch(routes: readonly Route[], calls: string[] = []): typeof fetch {
  return (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const method = (init.method ?? 'GET').toUpperCase();
    calls.push(`${method} ${url}`);
    const route = routes.find(
      (r) =>
        (r.method ?? 'GET') === method && (typeof r.match === 'string' ? url.startsWith(r.match) : r.match.test(url)),
    );
    return Promise.resolve(route ? route.respond(url, init) : apiError(404, 'not_found'));
  };
}

const contentFetch: typeof fetch = () => Promise.resolve(json(bundled));

export function renderApp(ui: ReactElement, api: ApiClient): ReturnType<typeof render> {
  return render(
    <ContentProvider fetchImpl={contentFetch}>
      <AppProvider api={api}>{ui}</AppProvider>
    </ContentProvider>,
  );
}

export const apiFor = (routes: readonly Route[], calls?: string[]): ApiClient =>
  createApiClient(routerFetch(routes, calls));
