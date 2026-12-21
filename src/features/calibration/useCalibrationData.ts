import type { ApiClient, ApiError, Versioned } from '../../api/client';
import type { Clip, Source } from '../../api/schemas';
import { useResource } from '../../lib/useResource';

export interface CalibrationData {
  readonly clips: readonly Clip[];
  readonly clip: Clip | undefined;
  readonly existing: Versioned<Source> | undefined;
  readonly ready: boolean;
  readonly noClips: boolean;
  readonly error: ApiError | undefined;
  readonly reload: () => void;
  readonly reloadSource: () => void;
}

/** The clip being edited: the chosen one if it is usable, otherwise the first usable clip. */
export function pickClip(clips: readonly Clip[], chosen: string | null): Clip | undefined {
  return clips.find((c) => c.sampleId === chosen) ?? clips.find((c) => c.kind !== 'camera');
}

/** Ready once the clip and the source list are known and, when a source exists, its current version is loaded. */
export function isReady(
  clip: Clip | undefined,
  sources: unknown,
  summary: Source | undefined,
  current: unknown,
): boolean {
  if (clip === undefined || sources === undefined) return false;
  return summary === undefined || current !== undefined;
}

/** Everything the calibration screen needs from the API: the clips, the source for the chosen clip and its ETag. */
export function useCalibrationData(
  api: ApiClient, chosen: string | null, version: number, allowCamera: boolean,
): CalibrationData {
  const catalog = useResource((signal) => api.catalog(signal), 'catalog');
  const sources = useResource((signal) => api.listSources(signal), 'sources', version);
  const clips = (catalog.data?.items ?? []).filter((c) => c.available && (allowCamera || c.kind !== 'camera'));
  const clip = pickClip(clips, chosen);
  const summary = sources.data?.find((s) => s.sampleId === clip?.sampleId);
  const load = summary ? (signal: AbortSignal) => api.getSource(summary.sourceId, signal) : null;
  const current = useResource(load, `source:${summary?.sourceId ?? ''}`, version);
  const reload = (): void => {
    catalog.reload();
    sources.reload();
    current.reload();
  };
  return {
    clips,
    clip,
    existing: current.data,
    ready: isReady(clip, sources.data, summary, current.data),
    noClips: catalog.data !== undefined && clips.length === 0,
    error: catalog.error ?? sources.error ?? current.error,
    reload,
    reloadSource: current.reload,
  };
}
