import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ApiClient } from '../api/client';
import type { ServerConfig } from '../api/schemas';

const FRESH_FOR_MS = 60_000;
const REQUEST_TIMEOUT_MS = 10_000;

type State =
  | { readonly status: 'loading' | 'unavailable' }
  | { readonly status: 'ready'; readonly config: ServerConfig; readonly expiresAt: number };

function freshConfig(state: State): ServerConfig | undefined {
  return state.status === 'ready' && Date.now() < state.expiresAt ? state.config : undefined;
}

function reuseUnchangedConfig(visible: ServerConfig | undefined, received: ServerConfig): ServerConfig {
  return visible && JSON.stringify(visible) === JSON.stringify(received) ? visible : received;
}

/** A validated policy snapshot shared by the notice and every media entry point. */
export function useServerConfig(api: ApiClient) {
  const [state, setState] = useState<State>({ status: 'loading' });
  const current = useRef(state);
  const pending = useRef<AbortController | null>(null);
  const publish = useCallback((value: State) => {
    current.current = value;
    setState(value);
  }, []);

  const load = useCallback(async (expected?: ServerConfig): Promise<boolean> => {
    if (expected && freshConfig(current.current) !== expected) return false;

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    try {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(REQUEST_TIMEOUT_MS)]);
      const config = await api.config(signal);
      if (controller.signal.aborted) return false;
      if (signal.aborted) {
        publish({ status: 'unavailable' });
        return false;
      }
      const confirmed = reuseUnchangedConfig(freshConfig(current.current), config);
      publish({ status: 'ready', config: confirmed, expiresAt: Date.now() + FRESH_FOR_MS });
      return confirmed === expected;
    } catch {
      if (!controller.signal.aborted) publish({ status: 'unavailable' });
      return false;
    }
  }, [api, publish]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => { if (active) void load(); });
    return () => {
      active = false;
      pending.current?.abort();
    };
  }, [load]);

  useEffect(() => {
    if (state.status !== 'ready') return undefined;
    const timer = window.setTimeout(() => {
      if (current.current !== state) return;
      pending.current?.abort();
      publish({ status: 'unavailable' });
    }, Math.max(0, state.expiresAt - Date.now()));
    return () => window.clearTimeout(timer);
  }, [state, publish]);

  return useMemo(() => ({
    state,
    config: state.status === 'ready' ? state.config : undefined,
    retry: () => {
      publish({ status: 'loading' });
      void load();
    },
    confirm: (config: ServerConfig) => load(config),
  }), [state, load, publish]);
}
