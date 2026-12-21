import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import type { ApiClient } from '../api/client';
import { useServerConfig } from './useServerConfig';

interface AppValue {
  readonly api: ApiClient;
  readonly server: ReturnType<typeof useServerConfig>;
  readonly sourceId: string | null;
  readonly sessionId: string | null;
  readonly selectSource: (id: string | null) => void;
  readonly selectSession: (id: string | null) => void;
  /** Bumped after any write, so lists that depend on it reload. */
  readonly version: number;
  readonly changed: () => void;
  /** Videos uploaded from this browser tab, played from the copy the browser already has. */
  readonly localVideos: ReadonlyMap<string, string>;
  readonly rememberVideo: (sampleId: string, file: File) => void;
}

const AppContext = createContext<AppValue | null>(null);

export function AppProvider({ api, children }: { readonly api: ApiClient; readonly children: ReactNode }): ReactNode {
  const server = useServerConfig(api);
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((n) => n + 1), []);
  const [localVideos, setLocalVideos] = useState<ReadonlyMap<string, string>>(new Map());
  const rememberVideo = useCallback((sampleId: string, file: File) => {
    setLocalVideos((known) => new Map(known).set(sampleId, URL.createObjectURL(file)));
  }, []);
  const selectSource = useCallback((id: string | null) => {
    setSourceId(id);
    setSessionId(null); // a session belongs to one source, so a different source clears it
  }, []);
  const value = useMemo<AppValue>(
    () => ({
      api, server, sourceId, sessionId, selectSource, selectSession: setSessionId, version, changed, localVideos,
      rememberVideo,
    }),
    [api, server, sourceId, sessionId, selectSource, version, changed, localVideos, rememberVideo],
  );
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppValue {
  const value = useContext(AppContext);
  if (!value) throw new Error('useApp must be used inside <AppProvider>');
  return value;
}
