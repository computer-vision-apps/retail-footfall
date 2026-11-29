import type { Results, Run } from '../../api/schemas';

/** Sums over a set of clips. Counts add; nothing here is averaged, so one clip cannot hide in a mean. */
export interface Totals {
  readonly clips: number;
  readonly countError: number;
  readonly missed: number;
  readonly falsePositives: number;
  readonly swaps: number;
  readonly idSwitches: number;
  readonly truthEvents: number;
}

export type Group = 'anchor' | 'hysteresis' | 'tracker' | 'cost' | 'detectors';
export type Split = 'dev' | 'test' | 'sealed';
export const SPLITS: readonly Split[] = ['dev', 'test', 'sealed'];

const EMPTY: Totals = {
  clips: 0,
  countError: 0,
  missed: 0,
  falsePositives: 0,
  swaps: 0,
  idSwitches: 0,
  truthEvents: 0,
};

export function addRun(total: Totals, run: Run): Totals {
  return {
    clips: total.clips + 1,
    countError: total.countError + run.entryAbsError + run.exitAbsError,
    missed: total.missed + run.missedCrossings,
    falsePositives: total.falsePositives + run.falsePositives,
    swaps: total.swaps + run.directionSwaps,
    idSwitches: total.idSwitches + run.idSwitches,
    truthEvents: total.truthEvents + run.truth.in + run.truth.out,
  };
}

export interface VariantRow {
  readonly variant: string;
  readonly dev: Totals;
  readonly test: Totals;
  readonly sealed: Totals;
}

/** One row per variant, with the tuning, held-out and sealed scenes summed separately. */
export function variantRows(results: Results, group: Group): readonly VariantRow[] {
  const rows = new Map<string, Omit<VariantRow, 'variant'>>();
  for (const clip of results.clips) {
    const runs = clip[group];
    if (!runs || typeof runs !== 'object') continue;
    const split: Split = clip.split === 'dev' || clip.split === 'sealed' ? clip.split : 'test';
    for (const [variant, run] of Object.entries(runs)) {
      const row = rows.get(variant) ?? { dev: EMPTY, test: EMPTY, sealed: EMPTY };
      rows.set(variant, { ...row, [split]: addRun(row[split], run) });
    }
  }
  return [...rows.entries()].map(([variant, totals]) => ({ variant, ...totals }));
}

export interface RestartSummary {
  readonly checkpoints: number;
  readonly replayExact: number;
  readonly windowExact: number;
  readonly windowDoubleCounted: number;
  readonly windowLost: number;
}

export function restartSummary(results: Results): RestartSummary {
  const all = results.clips.flatMap((c) => c.restart.checkpoints);
  return {
    checkpoints: all.length,
    replayExact: all.filter((c) => c.replayFromStart.identical).length,
    windowExact: all.filter((c) => c.rewindWindow.identical).length,
    windowDoubleCounted: all.reduce((s, c) => s + c.rewindWindow.doubleCounted, 0),
    windowLost: all.reduce((s, c) => s + c.rewindWindow.lost, 0),
  };
}

export const percent = (value: number | null): string => (value === null ? '—' : `${Math.round(value * 100)}%`);
