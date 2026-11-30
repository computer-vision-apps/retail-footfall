import { z } from 'zod';

/** Runtime schemas for every API response. A response that does not match is an error, never rendered. */

export const entrySide = z.enum(['left', 'right']);
export type EntrySide = z.infer<typeof entrySide>;

export const lineSchema = z.object({
  ax: z.number(),
  ay: z.number(),
  bx: z.number(),
  by: z.number(),
  entrySide,
});
export type Line = z.infer<typeof lineSchema>;

export const clipSchema = z.object({
  sampleId: z.string(),
  title: z.string(),
  width: z.number(),
  height: z.number(),
  fps: z.number(),
  frames: z.number(),
  durationSeconds: z.number(),
  conditions: z.array(z.string()),
  split: z.string(),
  license: z.string(),
  annotation: z.string(),
  subjects: z.string(),
  available: z.boolean(),
  /** Only built-in samples have a known true count. */
  expectedIn: z.number().nullable(),
  expectedOut: z.number().nullable(),
  kind: z.enum(['sample', 'stock', 'upload', 'camera']).default('sample'),
});
export type Clip = z.infer<typeof clipSchema>;

export const catalogSchema = z.object({ items: z.array(clipSchema), problem: z.string().nullable() });

/** What this server allows: the interface only offers what will work. */
export const configSchema = z.object({
  mode: z.enum(['local', 'demo']),
  uploads: z.boolean(),
  cameras: z.boolean(),
  maxUploadBytes: z.number(),
  maxUploadSeconds: z.number().default(1800),
  cameraMaxSeconds: z.number(),
});
export type ServerConfig = z.infer<typeof configSchema>;

export const sourceSchema = z.object({
  sourceId: z.string(),
  name: z.string(),
  kind: z.string(),
  sampleId: z.string(),
  configVersion: z.number(),
  config: z.object({
    line: lineSchema,
    anchor: z.enum(['foot', 'center']),
    bandFraction: z.number(),
    minTrackFrames: z.number(),
    minConfidence: z.number(),
  }),
  timezone: z.string(),
  retentionDays: z.number(),
  createdAt: z.string(),
  newSessionRequired: z.boolean().optional(),
});
export type Source = z.infer<typeof sourceSchema>;
export const sourcePageSchema = z.object({ items: z.array(sourceSchema), nextCursor: z.string().nullable() });

export const sessionStatus = z.enum(['QUEUED', 'RUNNING', 'STOPPED', 'COMPLETED', 'FAILED', 'INTERRUPTED']);
export type SessionStatus = z.infer<typeof sessionStatus>;

export const sessionSchema = z.object({
  sessionId: z.string(),
  sourceId: z.string(),
  status: sessionStatus,
  startedAt: z.string(),
  endedAt: z.string().nullable(),
  modelVersion: z.string(),
  configVersion: z.number(),
  initialOccupancy: z.number(),
  speed: z.number(),
  framesTotal: z.number().nullable(),
  fps: z.number().nullable(),
  lastFrame: z.number(),
  errorCode: z.string().nullable(),
});
export type Session = z.infer<typeof sessionSchema>;
export const sessionListSchema = z.object({ items: z.array(sessionSchema) });

export const freshness = z.enum(['live', 'stale', 'final', 'unknown']);
export type Freshness = z.infer<typeof freshness>;

export const summarySchema = z.object({
  sessionId: z.string(),
  sourceId: z.string(),
  status: sessionStatus,
  freshness,
  hasData: z.boolean(),
  entered: z.number(),
  exited: z.number(),
  initialOccupancy: z.number(),
  adjustmentTotal: z.number(),
  occupancyEstimate: z.number(),
  inconsistentEstimate: z.boolean(),
  estimated: z.boolean(),
  asOf: z.string().nullable(),
  lastFrameAt: z.string().nullable(),
  lastEventAt: z.string().nullable(),
  /** Where the last crossing is in the clip. Unlike lastEventAt it never runs ahead of a fast run. */
  lastEventMediaSeconds: z.number().nullable(),
  frameIndex: z.number(),
  framesTotal: z.number().nullable(),
  mediaSeconds: z.number(),
  degraded: z.boolean(),
  currentlyUnusable: z.boolean(),
  unusableFrames: z.number(),
  lastUnusableReason: z.string().nullable(),
  modelVersion: z.string(),
  configVersion: z.number(),
  errorCode: z.string().nullable(),
  generatedAt: z.string(),
});
export type Summary = z.infer<typeof summarySchema>;

export const eventSchema = z.object({
  eventId: z.string(),
  direction: z.enum(['IN', 'OUT']),
  occurredAt: z.string(),
  mediaSeconds: z.number().nullable(),
  frameIndex: z.number(),
  /** The detector's own score, or null for a detector without one (background subtraction). */
  detectorScore: z.number().nullable(),
  /** Frames the person had been followed when counted; null for runs recorded before v0.2. */
  trackHits: z.number().nullable(),
  algorithmVersion: z.string(),
});
export type CrossingEvent = z.infer<typeof eventSchema>;

const trackBox = z.tuple([z.number(), z.number(), z.number(), z.number(), z.number()]);

/** Per-frame boxes for overlay playback. Coordinates are in 1/scale of the frame; held by the server in memory only. */
export const trackTimelineSchema = z.object({
  scale: z.number().positive(),
  width: z.number().positive(),
  height: z.number().positive(),
  fps: z.number().positive(),
  stride: z.number(),
  complete: z.boolean(),
  truncated: z.boolean(),
  // [frame, [[track, x1, y1, x2, y2], ...]]
  frames: z.array(z.tuple([z.number(), z.array(trackBox)])),
  events: z.array(z.object({ frame: z.number(), direction: z.enum(['IN', 'OUT']), track: z.number() })),
});
export type TrackTimeline = z.infer<typeof trackTimelineSchema>;
export const eventPageSchema = z.object({ items: z.array(eventSchema), nextCursor: z.string().nullable() });

export const bucketSchema = z.object({
  index: z.number(),
  startSeconds: z.number(),
  startUtc: z.string(),
  entered: z.number(),
  exited: z.number(),
  net: z.number(),
  occupancyBeforeCorrections: z.number(),
});
export type Bucket = z.infer<typeof bucketSchema>;
export const timelineSchema = z.object({ bucketSeconds: z.number(), buckets: z.array(bucketSchema) });

export const adjustmentSchema = z.object({
  adjustmentId: z.string(),
  amount: z.number(),
  reason: z.string(),
  actor: z.string(),
  at: z.string(),
});
export type Adjustment = z.infer<typeof adjustmentSchema>;
export const adjustmentListSchema = z.object({ items: z.array(adjustmentSchema) });

const countPair = z.object({ in: z.number(), out: z.number() });
export const evaluationSchema = z.discriminatedUnion('available', [
  z.object({ available: z.literal(false) }),
  z.object({
    available: z.literal(true),
    annotation: z.string(),
    toleranceSeconds: z.number(),
    truth: countPair,
    predicted: countPair,
    entryAbsError: z.number(),
    exitAbsError: z.number(),
    entryPercentError: z.number().nullable(),
    exitPercentError: z.number().nullable(),
    matchedEvents: z.number(),
    falsePositives: z.number(),
    missedCrossings: z.number(),
    directionSwaps: z.number(),
    events: z.array(
      z.object({
        frame: z.number(),
        mediaSeconds: z.number(),
        direction: z.enum(['IN', 'OUT']),
        outcome: z.enum(['matched', 'false_positive', 'missed']),
      }),
    ),
  }),
]);
export type Evaluation = z.infer<typeof evaluationSchema>;

/** One scored run of the counting pipeline on one clip (see backend/src/footfall/evaluation/runner.py). */
export const runSchema = z.looseObject({
  truth: countPair,
  predicted: countPair,
  entryAbsError: z.number(),
  exitAbsError: z.number(),
  missedCrossings: z.number(),
  falsePositives: z.number(),
  directionSwaps: z.number(),
  occupancyDriftMax: z.number(),
  detectorPrecision: z.number().nullable(),
  detectorRecall: z.number().nullable(),
  idSwitches: z.number(),
  fragments: z.number(),
  unusableFrames: z.number(),
  totalMsP50: z.number(),
  totalMsP95: z.number(),
});
export type Run = z.infer<typeof runSchema>;

export const resultsSchema = z.object({
  schemaVersion: z.literal(1),
  // Plain facts (strings and numbers) plus the SHA-256 fingerprint of each counting source file.
  environment: z.record(z.string(), z.union([z.string(), z.number(), z.record(z.string(), z.string())])),
  tolerance: z.object({ seconds: z.number(), occupancyIntervalSeconds: z.number() }),
  clips: z.array(
    z.looseObject({
      scene: z.string(),
      split: z.string(),
      frames: z.number(),
      fps: z.number(),
      baseline: runSchema,
      anchor: z.record(z.string(), runSchema),
      hysteresis: z.record(z.string(), runSchema),
      tracker: z.record(z.string(), runSchema),
      cost: z.record(z.string(), runSchema),
      detectors: z.record(z.string(), runSchema).optional(),
      restart: z.object({
        referenceEvents: z.number(),
        checkpoints: z.array(
          z.object({
            checkpoint: z.number(),
            replayFromStart: z.object({ identical: z.boolean() }),
            rewindWindow: z.object({ identical: z.boolean(), doubleCounted: z.number(), lost: z.number() }),
          }),
        ),
      }),
    }),
  ),
});
export type Results = z.infer<typeof resultsSchema>;

const realClipSchema = z.looseObject({
  clip: z.string(),
  predicted: z.object({ in: z.number(), out: z.number() }),
  counting: z
    .looseObject({ entry_truth: z.number(), exit_truth: z.number(), missed: z.number(), falseCounts: z.number() })
    .optional(),
  detector: z.looseObject({ precision: z.number().nullable(), recall: z.number().nullable() }).optional(),
  tracking: z.looseObject({ mota: z.number(), idf1: z.number(), id_switches: z.number() }).optional(),
});

const realRunSchema = z.looseObject({
  totals: z.looseObject({
    truth: z.object({ in: z.number(), out: z.number() }),
    entryAbsError: z.number(),
    exitAbsError: z.number(),
    missed: z.number(),
    falseCounts: z.number(),
    occupancyDriftMax: z.number().nullable(),
    meanMota: z.number().nullable(),
    meanIdf1: z.number().nullable(),
    idSwitches: z.number(),
  }),
  clips: z.array(realClipSchema),
});
export type RealRun = z.infer<typeof realRunSchema>;

/** Measured accuracy on the held-out real clips (python -m footfall.evaluation.realeval). */
export const realResultsSchema = z.looseObject({
  environment: z.record(z.string(), z.unknown()),
  split: z.string(),
  stride: z.number(),
  results: z.record(z.string(), realRunSchema),
});
export type RealResults = z.infer<typeof realResultsSchema>;

export const errorBodySchema = z.object({
  error: z.object({ code: z.string(), message: z.string(), correlationId: z.string().optional() }),
});
