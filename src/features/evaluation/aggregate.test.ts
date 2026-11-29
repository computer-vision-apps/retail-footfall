import { describe, expect, it } from 'vitest';
import { resultsSchema } from '../../api/schemas';
import { results } from '../../test/fixtures';
import { addRun, percent, restartSummary, variantRows } from './aggregate';

const parsed = resultsSchema.parse(results());

describe('aggregate', () => {
  it('adds a run to a total without averaging', () => {
    const run = parsed.clips[0]?.baseline;
    if (!run) throw new Error('fixture');
    const total = addRun(addRun({ clips: 0, countError: 0, missed: 0, falsePositives: 0, swaps: 0, idSwitches: 0, truthEvents: 0 }, run), run);
    // each run: |3-3| + |1-2| = 1 count error, 1 missed, 5 true crossings, 1 id switch
    expect(total).toMatchObject({ clips: 2, countError: 2, missed: 2, truthEvents: 10, idSwitches: 2 });
  });

  it('sums each variant over the tuning and held-out scenes separately', () => {
    const rows = variantRows(parsed, 'anchor');
    const foot = rows.find((r) => r.variant === 'anchor=foot');
    const centre = rows.find((r) => r.variant === 'anchor=center');
    expect(foot?.dev).toMatchObject({ clips: 1, countError: 1 });
    expect(foot?.test).toMatchObject({ clips: 1, falsePositives: 4 });
    expect(foot?.sealed).toMatchObject({ clips: 1, missed: 2, countError: 2, truthEvents: 5 });
    expect(centre?.dev.countError).toBe(3); // entry error 2 + exit error 1
    expect(centre?.test.clips).toBe(0);
    expect(centre?.sealed.clips).toBe(0);
  });

  it('skips a group a clip did not run (the pretrained detector was optional)', () => {
    const rows = variantRows(parsed, 'detectors');
    expect(rows.map((r) => r.variant).sort()).toEqual(['motion', 'yolox']);
    expect(rows.every((r) => r.dev.clips === 0)).toBe(true);
  });

  it('summarises the two restart protocols', () => {
    expect(restartSummary(parsed)).toEqual({
      checkpoints: 2,
      replayExact: 2,
      windowExact: 1,
      windowDoubleCounted: 3,
      windowLost: 0,
    });
  });

  it('[EV-04] keeps sealed scenes out of the tuning and held-out totals', () => {
    const rows = variantRows(parsed, 'anchor');
    const foot = rows.find((r) => r.variant === 'anchor=foot');
    expect((foot?.dev.clips ?? 0) + (foot?.test.clips ?? 0) + (foot?.sealed.clips ?? 0)).toBe(3);
    expect(foot?.dev.truthEvents).toBe(5);
  });

  it('accepts a nested code fingerprint in the environment record', () => {
    const fingerprint = parsed.environment.countingSources;
    expect(typeof fingerprint).toBe('object');
    expect(JSON.stringify(fingerprint)).toMatch(/"vision\/motion\.py":"[0-9a-f]{64}"/);
  });

  it('formats a ratio as a percent, or a dash when there is no denominator', () => {
    expect(percent(0.875)).toBe('88%');
    expect(percent(null)).toBe('—');
  });
});
