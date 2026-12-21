import { act, renderHook, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import type { ApiClient } from '../api/client';
import type { ServerConfig } from '../api/schemas';
import { apiFor } from '../test/helpers';
import { useServerConfig } from './useServerConfig';

const local: ServerConfig = {
  mode: 'local', uploads: true, cameras: true, maxUploadBytes: 200_000_000, maxUploadSeconds: 1800,
  cameraMaxSeconds: 600, demoRetentionMinutes: null,
};
const demo: ServerConfig = { ...local, mode: 'demo', cameras: false, demoRetentionMinutes: 30 };

function deferred() {
  let resolve: (value: ServerConfig) => void = () => undefined;
  let reject: (failure: Error) => void = () => undefined;
  const promise = new Promise<ServerConfig>((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}

it('retries an unavailable policy and requires fresh consent when it verifies a different mode', async () => {
  const config = vi.fn<ApiClient['config']>().mockRejectedValueOnce(new Error('unavailable'))
    .mockResolvedValueOnce(local).mockResolvedValueOnce(demo).mockResolvedValue({ ...demo });
  const api = { ...apiFor([]), config };
  const { result } = renderHook(() => useServerConfig(api));
  await waitFor(() => expect(result.current.state.status).toBe('unavailable'));
  await act(() => { result.current.retry(); return Promise.resolve(); });
  expect(result.current.config).toBe(local);
  await act(async () => expect(await result.current.confirm(local)).toBe(false));
  expect(result.current.config).toBe(demo);
  await act(async () => expect(await result.current.confirm(local)).toBe(false));
  expect(config).toHaveBeenCalledTimes(3);
  await act(async () => expect(await result.current.confirm(demo)).toBe(true));
  expect(result.current.config).toBe(demo);
});

it.each(['success', 'failure'])('ignores an older config %s when a new check has won', async (outcome) => {
  const old = deferred();
  const config = vi.fn<ApiClient['config']>().mockResolvedValueOnce(local)
    .mockReturnValueOnce(old.promise).mockResolvedValueOnce(demo);
  const api = { ...apiFor([]), config };
  const { result } = renderHook(() => useServerConfig(api));
  await waitFor(() => expect(result.current.config).toBe(local));
  let older: Promise<boolean> = Promise.resolve(true);
  act(() => { older = result.current.confirm(local); });
  await act(async () => expect(await result.current.confirm(local)).toBe(false));
  expect(config.mock.calls[1]?.[0]?.aborted).toBe(true);
  await act(async () => {
    if (outcome === 'success') old.resolve(local);
    else old.reject(new Error('late'));
    expect(await older).toBe(false);
  });
  expect(result.current.config).toBe(demo);
});

it('expires an old policy and ignores a pending confirmation after expiry', async () => {
  vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] });
  try {
    const pending = deferred();
    const config = vi.fn<ApiClient['config']>().mockResolvedValueOnce(local).mockReturnValueOnce(pending.promise);
    const api = { ...apiFor([]), config };
    const { result } = renderHook(() => useServerConfig(api));
    await act(() => Promise.resolve());
    let confirmation: Promise<boolean> = Promise.resolve(true);
    act(() => { confirmation = result.current.confirm(local); });
    act(() => { vi.advanceTimersByTime(60_000); });
    expect(result.current.state.status).toBe('unavailable');
    expect(config.mock.calls[1]?.[0]?.aborted).toBe(true);
    await act(async () => {
      pending.resolve(local);
      expect(await confirmation).toBe(false);
    });
    expect(result.current.config).toBeUndefined();
  } finally {
    vi.useRealTimers();
  }
});
