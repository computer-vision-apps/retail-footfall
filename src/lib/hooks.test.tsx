import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/client';
import { summary } from '../test/fixtures';
import { apiFor, json } from '../test/helpers';
import { followSummary, type Handlers } from './followSummary';
import { useResource } from './useResource';
import { useSummary } from './useSummary';

function deferred<T>(): { promise: Promise<T>; resolve: (v: T) => void; reject: (e: unknown) => void } {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('useResource', () => {
  it('loads data and reports loading', async () => {
    const { result } = renderHook(() => useResource(() => Promise.resolve('hello'), 'k'));
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data).toBe('hello'));
    expect(result.current.loading).toBe(false);
  });

  it('drops the old data at once when the key changes, so a reply for another thing is never shown', async () => {
    const { result, rerender } = renderHook(
      ({ key }) => useResource(() => Promise.resolve(`data for ${key}`), key),
      { initialProps: { key: 'a' } },
    );
    await waitFor(() => expect(result.current.data).toBe('data for a'));
    rerender({ key: 'b' });
    expect(result.current.data).toBeUndefined();
    await waitFor(() => expect(result.current.data).toBe('data for b'));
  });

  it('keeps showing the current data while a refresh is in flight', async () => {
    let n = 0;
    const { result, rerender } = renderHook(
      ({ refresh }) => useResource(() => Promise.resolve(++n), 'k', refresh),
      { initialProps: { refresh: 0 } },
    );
    await waitFor(() => expect(result.current.data).toBe(1));
    rerender({ refresh: 1 });
    expect(result.current.data).toBe(1);
    await waitFor(() => expect(result.current.data).toBe(2));
  });

  it('ignores a late reply from a request that is no longer wanted', async () => {
    const first = deferred<string>();
    const second = deferred<string>();
    const { result, rerender } = renderHook(
      ({ key }) => useResource(() => (key === 'a' ? first.promise : second.promise), key),
      { initialProps: { key: 'a' } },
    );
    rerender({ key: 'b' });
    second.resolve('B');
    await waitFor(() => expect(result.current.data).toBe('B'));
    await act(async () => {
      first.resolve('A');
      await first.promise;
    });
    expect(result.current.data).toBe('B');
  });

  it('aborts the request when the component goes away', () => {
    const signals: AbortSignal[] = [];
    const { unmount } = renderHook(() =>
      useResource((signal) => {
        signals.push(signal);
        return new Promise<string>(() => undefined);
      }, 'k'),
    );
    unmount();
    expect(signals[0]?.aborted).toBe(true);
  });

  it('reports an ApiError, wrapping anything else as a network error', async () => {
    const api = renderHook(() => useResource(() => Promise.reject(new ApiError(404, 'not_found', 'gone')), 'k'));
    await waitFor(() => expect(api.result.current.error?.code).toBe('not_found'));
    const other = renderHook(() => useResource(() => Promise.reject(new Error('boom')), 'k'));
    await waitFor(() => expect(other.result.current.error?.code).toBe('network'));
  });

  it('does nothing without a loader', () => {
    const { result } = renderHook(() => useResource(null, 'k'));
    expect(result.current).toMatchObject({ data: undefined, error: undefined, loading: false });
  });

  it('reloads on demand', async () => {
    let n = 0;
    const { result } = renderHook(() => useResource(() => Promise.resolve(++n), 'k'));
    await waitFor(() => expect(result.current.data).toBe(1));
    act(() => result.current.reload());
    await waitFor(() => expect(result.current.data).toBe(2));
  });
});

class FakeStream {
  static last: FakeStream | undefined;
  closed = false;
  listeners = new Map<string, ((event: Event) => void)[]>();
  constructor(readonly url: string) {
    FakeStream.last = this;
  }
  addEventListener(type: string, fn: (event: Event) => void): void {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }
  close(): void {
    this.closed = true;
  }
  emit(type: string, data?: unknown): void {
    const event: Event = data === undefined ? new Event(type) : new MessageEvent(type, { data: JSON.stringify(data) });
    for (const fn of this.listeners.get(type) ?? []) fn(event);
  }
}
const factory = (url: string): EventSource => new FakeStream(url) as unknown as EventSource;

function recorder(): { handlers: Handlers; seen: { summaries: string[]; connections: string[]; errors: unknown[] } } {
  const seen = { summaries: [] as string[], connections: [] as string[], errors: [] as unknown[] };
  return {
    seen,
    handlers: {
      onSummary: (s) => seen.summaries.push(`${s.status}:${s.entered}`),
      onConnection: (c) => seen.connections.push(c),
      onError: (e) => seen.errors.push(e?.code),
    },
  };
}

describe('followSummary', () => {
  beforeEach(() => {
    FakeStream.last = undefined; // each test must see only its own stream
  });

  it('reads once and opens no stream for a finished session', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/s/summary', respond: () => json(summary()) }]);
    const { handlers, seen } = recorder();
    followSummary(api, 's', factory, handlers);
    await waitFor(() => expect(seen.connections).toEqual(['closed']));
    expect(FakeStream.last).toBeUndefined();
  });

  it('follows the stream while running and closes it when the run ends', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions/s/summary', respond: () => json(summary({ status: 'RUNNING', freshness: 'live' })) },
    ]);
    const { handlers, seen } = recorder();
    followSummary(api, 's', factory, handlers);
    await waitFor(() => expect(FakeStream.last).toBeDefined());
    const stream = FakeStream.last as FakeStream;
    expect(stream.url).toBe('/api/v1/sessions/s/stream');
    stream.emit('open');
    stream.emit('summary', summary({ status: 'RUNNING', entered: 5 }));
    stream.emit('summary', summary({ status: 'COMPLETED', entered: 6 }));
    expect(seen.summaries.slice(-2)).toEqual(['RUNNING:5', 'COMPLETED:6']);
    expect(stream.closed).toBe(true);
    expect(seen.connections.at(-1)).toBe('closed');
  });

  it('ignores a stream message that is not a valid summary', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions/s/summary', respond: () => json(summary({ status: 'RUNNING' })) },
    ]);
    const { handlers, seen } = recorder();
    followSummary(api, 's', factory, handlers);
    await waitFor(() => expect(FakeStream.last).toBeDefined());
    const before = seen.summaries.length;
    (FakeStream.last as FakeStream).emit('summary', { nonsense: true });
    expect(seen.summaries.length).toBe(before);
  });

  it('[OV-06] says it is reconnecting, then falls back to polling after repeated failures', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let calls = 0;
    const api = apiFor([
      {
        match: '/api/v1/sessions/s/summary',
        respond: () => json(summary({ status: ++calls < 3 ? 'RUNNING' : 'COMPLETED', entered: calls })),
      },
    ]);
    const { handlers, seen } = recorder();
    const stop = followSummary(api, 's', factory, handlers);
    await vi.waitFor(() => expect(FakeStream.last).toBeDefined());
    const stream = FakeStream.last as FakeStream;
    stream.emit('error');
    expect(seen.connections.at(-1)).toBe('reconnecting');
    stream.emit('error');
    stream.emit('error');
    expect(seen.connections.at(-1)).toBe('polling');
    await vi.advanceTimersByTimeAsync(2100);
    await vi.advanceTimersByTimeAsync(2100);
    await vi.waitFor(() => expect(seen.connections.at(-1)).toBe('closed'));
    stop();
    vi.useRealTimers();
  });

  it('polls when the browser has no EventSource', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions/s/summary', respond: () => json(summary({ status: 'RUNNING' })) },
    ]);
    const { handlers, seen } = recorder();
    const stop = followSummary(api, 's', null, handlers);
    await waitFor(() => expect(seen.connections).toContain('polling'));
    stop();
  });

  it('reports a failed read and stops cleanly', async () => {
    const api = apiFor([]);
    const { handlers, seen } = recorder();
    const stop = followSummary(api, 'missing', factory, handlers);
    await waitFor(() => expect(seen.errors).toEqual(['not_found']));
    stop();
  });
});

describe('useSummary', () => {
  it('is idle without a session', () => {
    const { result } = renderHook(() => useSummary(apiFor([]), null, null));
    expect(result.current).toMatchObject({ summary: undefined, connection: 'idle' });
  });

  it('reports the summary of the selected session and drops it when another is chosen', async () => {
    const api = apiFor([
      { match: '/api/v1/sessions/one/summary', respond: () => json(summary({ sessionId: 'one', entered: 1 })) },
      { match: '/api/v1/sessions/two/summary', respond: () => json(summary({ sessionId: 'two', entered: 2 })) },
    ]);
    const { result, rerender } = renderHook(({ id }) => useSummary(api, id, null), { initialProps: { id: 'one' } });
    await waitFor(() => expect(result.current.summary?.entered).toBe(1));
    rerender({ id: 'two' });
    expect(result.current.summary).toBeUndefined();
    await waitFor(() => expect(result.current.summary?.entered).toBe(2));
  });

  it('[OV-10] keeps the server freshness while updates arrive, and calls a live run stale after 6 s without any', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reachable = true;
    try {
      const api = apiFor([{ match: '/api/v1/sessions/s/summary', respond: () => (reachable
        ? json(summary({ status: 'RUNNING', freshness: 'live' }))
        : Promise.reject(new TypeError('Failed to fetch'))) }]);
      const { result } = renderHook(() => useSummary(api, 's', null));
      await vi.waitFor(() => expect(result.current.freshness).toBe('live'));
      reachable = false;
      await act(() => vi.advanceTimersByTimeAsync(5000));
      expect(result.current).toMatchObject({ freshness: 'live', silent: false }); // a short gap is normal
      await act(() => vi.advanceTimersByTimeAsync(2500)); // the clock is checked once a second, so by 7.5 s at most
      expect(result.current).toMatchObject({ freshness: 'stale', silent: true });
    } finally {
      vi.useRealTimers();
    }
  });

  it('never upgrades a run the server already calls stale, unknown or final', async () => {
    const api = apiFor([{ match: '/api/v1/sessions/s/summary', respond: () => json(summary({ freshness: 'final' })) }]);
    const { result } = renderHook(() => useSummary(api, 's', null));
    await waitFor(() => expect(result.current.freshness).toBe('final'));
    expect(result.current.silent).toBe(false);
  });

  it('can be refreshed', async () => {
    let n = 0;
    const api = apiFor([{ match: '/api/v1/sessions/s/summary', respond: () => json(summary({ entered: ++n })) }]);
    const { result } = renderHook(() => useSummary(api, 's', null));
    await waitFor(() => expect(result.current.summary?.entered).toBe(1));
    act(() => result.current.refresh());
    await waitFor(() => expect(result.current.summary?.entered).toBe(2));
  });
});
