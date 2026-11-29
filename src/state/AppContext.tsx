import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import type { ApiClient } from '../api/client';

interface AppValue {
  readonly api: ApiClient;
  readonly sourceId: string | null;
  readonly sessionId: string | null;
  readonly selectSource: (id: string | null) => void;
  readonly selectSession: (id: string | null) => void;
  /** Bumped after any write, so lists that depend on it reload. */
  readonly version: number;
  readonly changed: () => void;
}

const AppContext = createContext<AppValue | null>(null);

export function AppProvider({ api, children }: { readonly api: ApiClient; readonly children: ReactNode }): ReactNode {
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((n) => n + 1), []);
  const selectSource = useCallback((id: string | null) => {
    setSourceId(id);
    setSessionId(null); // a session belongs to one source, so a different source clears it
  }, []);
  const value = useMemo<AppValue>(
    () => ({ api, sourceId, sessionId, selectSource, selectSession: setSessionId, version, changed }),
    [api, sourceId, sessionId, selectSource, version, changed],
  );
  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppValue {
  const value = useContext(AppContext);
  if (!value) throw new Error('useApp must be used inside <AppProvider>');
  return value;
}
