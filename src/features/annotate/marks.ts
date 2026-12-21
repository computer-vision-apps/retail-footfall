import { z } from 'zod';
import { lineSchema, type Line } from '../../api/schemas';

/** The truth file format read by backend/src/footfall/evaluation/realdata.py (TruthFile). Keep them in step. */
export const markSchema = z.object({
  time_ms: z.number().int().min(0).max(86_400_000),
  direction: z.enum(['IN', 'OUT']),
});
export type Mark = z.infer<typeof markSchema>;
export type Direction = Mark['direction'];

export const truthSchema = z.object({
  schemaVersion: z.literal(1),
  clip: z.string().min(1).max(60),
  line: lineSchema,
  annotation: z.object({
    method: z.string().min(1).max(400),
    annotator: z.string().min(1).max(120),
    date: z.string().regex(/^\d{4}-\d{2}-\d{2}$/),
    reviewedByPerson: z.boolean(),
    confidence: z.enum(['high', 'medium', 'low']),
  }),
  events: z.array(markSchema).max(10_000),
});
export type TruthDocument = z.infer<typeof truthSchema>;

export const MAX_MARKS_FILE_BYTES = 2_000_000;

/** Adds a mark in time order. The same direction at the same millisecond is one mark, not two. */
export function addMark(marks: readonly Mark[], mark: Mark): Mark[] {
  if (marks.some((m) => m.time_ms === mark.time_ms && m.direction === mark.direction)) return [...marks];
  return [...marks, mark].sort((a, b) => a.time_ms - b.time_ms || a.direction.localeCompare(b.direction));
}

export const removeMark = (marks: readonly Mark[], index: number): Mark[] => marks.filter((_, i) => i !== index);

export const toMilliseconds = (seconds: number): number => Math.max(0, Math.round(seconds * 1000));

interface BuildInput {
  readonly clip: string;
  readonly line: Line;
  readonly marks: readonly Mark[];
  readonly annotator: string;
  readonly method: string;
  readonly today: string;
  readonly reviewedByPerson?: boolean;
}

/** Drafts and explicitly reviewed files share the same portable format. */
export function buildTruth({
  clip, line, marks, annotator, method, today, reviewedByPerson = false,
}: BuildInput): TruthDocument {
  return {
    schemaVersion: 1,
    clip: clip.trim(),
    line,
    annotation: { method, annotator: annotator.trim(), date: today, reviewedByPerson,
      confidence: reviewedByPerson ? 'medium' : 'low' },
    events: [...marks],
  };
}

/** Reads a truth file chosen by the user. Anything that is not a valid truth document is refused (null). */
export function parseTruth(text: string): TruthDocument | null {
  try {
    const result = truthSchema.safeParse(JSON.parse(text));
    return result.success ? result.data : null;
  } catch {
    return null;
  }
}

export type KeyCommand = 'toggle' | 'back' | 'forward' | 'in' | 'out';

const KEYS: Readonly<Record<string, KeyCommand>> = {
  ' ': 'toggle',
  k: 'toggle',
  ArrowLeft: 'back',
  ',': 'back',
  ArrowRight: 'forward',
  '.': 'forward',
  i: 'in',
  I: 'in',
  o: 'out',
  O: 'out',
};

/** Keyboard shortcuts while the player has focus. */
export const keyCommand = (key: string): KeyCommand | null => KEYS[key] ?? null;
