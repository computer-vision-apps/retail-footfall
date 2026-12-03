import { z } from 'zod';

// Measured accuracy on the held-out real clips (python -m footfall.evaluation.realeval), as the server serves it.

const realClipSchema = z.looseObject({
  clip: z.string(),
  group: z.string().optional(),
  provenance: z
    .looseObject({
      source: z.looseObject({ author: z.string(), pageUrl: z.string().startsWith('https://') }),
      labels: z.looseObject({ state: z.string(), annotator: z.string().nullable(), marks: z.number() }),
    })
    .optional(),
  predicted: z.object({ in: z.number(), out: z.number() }),
  counting: z
    .looseObject({ entry_truth: z.number(), exit_truth: z.number(), missed: z.number(), falseCounts: z.number() })
    .optional(),
  detector: z.looseObject({ precision: z.number().nullable(), recall: z.number().nullable() }).optional(),
  tracking: z.looseObject({ mota: z.number(), idf1: z.number(), id_switches: z.number() }).optional(),
});

const realTotalsSchema = z.looseObject({
  truth: z.object({ in: z.number(), out: z.number() }),
  entryAbsError: z.number(),
  exitAbsError: z.number(),
  missed: z.number(),
  falseCounts: z.number(),
  occupancyDriftMax: z.number().nullable(),
  meanMota: z.number().nullable(),
  meanIdf1: z.number().nullable(),
  idSwitches: z.number(),
});

/** Street and doorway footage are totalled apart, with the raw counts and who made the truth. */
const realGroupSchema = realTotalsSchema.extend({
  clips: z.number(),
  predicted: z.object({ in: z.number(), out: z.number() }),
  matched: z.number(),
  labelStates: z.array(z.string()),
  unscored: z.array(z.string()),
});
export type RealGroup = z.infer<typeof realGroupSchema>;

const realRunSchema = z.looseObject({
  totals: realTotalsSchema,
  groups: z.record(z.string(), realGroupSchema).optional(),
  clips: z.array(realClipSchema),
});
export type RealRun = z.infer<typeof realRunSchema>;

/** Measured accuracy on the held-out real clips (python -m footfall.evaluation.realeval). */
export const realResultsSchema = z.looseObject({
  environment: z.record(z.string(), z.unknown()),
  split: z.string(),
  stride: z.number(),
  /** The counting lines used, saved before scoring; null when the lines frozen with the split were used. */
  calibration: z
    .looseObject({
      name: z.string(),
      exploratory: z.boolean(),
      revision: z.string(),
      informedBy: z.array(z.string()),
    })
    .nullable()
    .optional(),
  results: z.record(z.string(), realRunSchema),
});
export type RealResults = z.infer<typeof realResultsSchema>;
