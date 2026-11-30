import {
  adjustmentListSchema,
  adjustmentSchema,
  catalogSchema,
  clipSchema,
  configSchema,
  eventPageSchema,
  evaluationSchema,
  realResultsSchema,
  resultsSchema,
  sessionListSchema,
  sessionSchema,
  sourcePageSchema,
  sourceSchema,
  summarySchema,
  timelineSchema,
  trackTimelineSchema,
  type Adjustment,
  type Clip,
  type Evaluation,
  type Line,
  type Results,
  type Session,
  type Source,
  type Summary,
} from './schemas';
import { createTransport } from './transport';

export { ApiError, type Versioned } from './transport';

export interface SessionStart {
  readonly sourceId: string;
  readonly initialOccupancy: number;
  readonly detector: 'motion' | 'yolox';
  readonly speed: number;
  /** Process every Nth frame; omitted means the server's default for the detector. */
  readonly stride?: number;
  /** Omitted means the tracker measured best for the detector. */
  readonly tracker?: Tracker;
}

export type Tracker = 'bytetrack' | 'sort' | 'greedy';

export interface SourceCreate {
  readonly name: string;
  readonly sampleId: string;
  readonly timezone: string;
  readonly line: Line;
}

const enc = encodeURIComponent;
const sessionPath = (id: string): string => `/api/v1/sessions/${enc(id)}`;
const sourcePath = (id: string): string => `/api/v1/sources/${enc(id)}`;

type Transport = ReturnType<typeof createTransport>;

/** Your own videos and cameras, and what the server allows. */
function mediaCalls({ send, read }: Transport) {
  return {
    config: (signal?: AbortSignal) => read(configSchema, '/api/v1/config', { signal }),
    addCamera: (index: number): Promise<Clip> =>
      read(clipSchema, '/api/v1/cameras', { method: 'POST', body: { index } }),
    videoUrl: (sampleId: string) => `/api/v1/catalog/${enc(sampleId)}/video`,
    uploadVideo: (file: File, name: string): Promise<Clip> =>
      read(clipSchema, `/api/v1/uploads?name=${enc(name)}`, {
        method: 'POST',
        raw: file,
        headers: { 'Content-Type': file.type || 'video/mp4' },
      }),
    deleteUpload: async (id: string): Promise<void> => {
      await send(`/api/v1/uploads/${enc(id)}`, { method: 'DELETE' });
    },
  };
}

export function createApiClient(fetchImpl: typeof fetch = (...args) => fetch(...args)) {
  const transport = createTransport(fetchImpl);
  const { send, read, versioned } = transport;

  return {
    catalog: (signal?: AbortSignal) => read(catalogSchema, '/api/v1/catalog', { signal }),
    ...mediaCalls(transport),
    frameUrl: (sampleId: string, index: number) =>
      `/api/v1/catalog/${enc(sampleId)}/frame.jpg?index=${Math.max(0, Math.trunc(index))}`,
    listSources: async (signal?: AbortSignal): Promise<Source[]> =>
      (await read(sourcePageSchema, '/api/v1/sources?limit=200', { signal })).items,
    getSource: (id: string, signal?: AbortSignal) => versioned(sourceSchema, sourcePath(id), { signal }),
    createSource: (input: SourceCreate) =>
      versioned(sourceSchema, '/api/v1/sources', {
        method: 'POST',
        body: { name: input.name, sampleId: input.sampleId, timezone: input.timezone, config: { line: input.line } },
      }),
    updateLine: (id: string, line: Line, etag: string) =>
      versioned(sourceSchema, `${sourcePath(id)}/line`, { method: 'PATCH', body: line, headers: { 'If-Match': etag } }),
    deleteSource: async (id: string): Promise<void> => {
      await send(sourcePath(id), { method: 'DELETE' });
    },
    startSession: (input: SessionStart): Promise<Session> =>
      read(sessionSchema, '/api/v1/sessions', { method: 'POST', body: input }),
    listSessions: async (signal?: AbortSignal): Promise<Session[]> =>
      (await read(sessionListSchema, '/api/v1/sessions?limit=50', { signal })).items,
    getSession: (id: string, signal?: AbortSignal): Promise<Session> =>
      read(sessionSchema, sessionPath(id), { signal }),
    stopSession: (id: string): Promise<Session> => read(sessionSchema, `${sessionPath(id)}/stop`, { method: 'POST' }),
    resumeSession: (id: string): Promise<Session> =>
      read(sessionSchema, `${sessionPath(id)}/resume`, { method: 'POST' }),
    deleteSession: async (id: string): Promise<void> => {
      await send(sessionPath(id), { method: 'DELETE' });
    },
    summary: (id: string, signal?: AbortSignal): Promise<Summary> =>
      read(summarySchema, `${sessionPath(id)}/summary`, { signal }),
    events: (id: string, limit = 20, signal?: AbortSignal) =>
      read(eventPageSchema, `${sessionPath(id)}/events?limit=${limit}`, { signal }),
    timeline: (id: string, bucketSeconds: number, signal?: AbortSignal) =>
      read(timelineSchema, `${sessionPath(id)}/timeline?bucketSeconds=${bucketSeconds}`, { signal }),
    listAdjustments: async (id: string, signal?: AbortSignal): Promise<Adjustment[]> =>
      (await read(adjustmentListSchema, `${sessionPath(id)}/adjustments`, { signal })).items,
    addAdjustment: (id: string, amount: number, reason: string): Promise<Adjustment> =>
      read(adjustmentSchema, `${sessionPath(id)}/adjustments`, { method: 'POST', body: { amount, reason } }),
    evaluation: (id: string, signal?: AbortSignal): Promise<Evaluation> =>
      read(evaluationSchema, `${sessionPath(id)}/evaluation`, { signal }),
    results: (signal?: AbortSignal): Promise<Results> => read(resultsSchema, '/api/v1/evaluation/results', { signal }),
    realResults: (signal?: AbortSignal) => read(realResultsSchema, '/api/v1/evaluation/real', { signal }),
    tracks: (id: string, signal?: AbortSignal) => read(trackTimelineSchema, `${sessionPath(id)}/tracks`, { signal }),
    previewUrl: (id: string, tick: number) => `${sessionPath(id)}/preview.jpg?t=${tick}`,
    exportUrl: (id: string) => `${sessionPath(id)}/export.csv`,
    streamUrl: (id: string) => `${sessionPath(id)}/stream`,
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
