import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { results } from '../../test/fixtures';
import { apiError, apiFor, json, renderApp } from '../../test/helpers';
import { Evaluation } from './Evaluation';

const run = (entryError: number, extra: Record<string, unknown> = {}) => ({
  settings: {},
  totals: {
    clips: 2, truth: { in: 26, out: 6 }, entryAbsError: entryError, exitAbsError: 3, missed: 8, falseCounts: 3,
    occupancyDriftMax: 3, meanMota: 0.502, meanIdf1: 0.523, idSwitches: 76, ...extra,
  },
  clips: [
    {
      clip: 'mot17-04', predicted: { in: 8, out: 4 },
      counting: { entry_truth: 8, exit_truth: 4, missed: 1, falseCounts: 1 },
      detector: { precision: 0.96, recall: 0.53 }, tracking: { mota: 0.39, idf1: 0.51, id_switches: 40 },
    },
    { clip: 'pexels-3647789', predicted: { in: 9, out: 4 } },
  ],
});

const real = {
  environment: { date: '2026-11-30T06:15:41+00:00', cpu: 'AMD64 Family 25', revision: 'abc1234', countingSources: {} },
  split: 'test',
  stride: 1,
  results: {
    'motion+greedy': run(13, { meanMota: null, meanIdf1: null, occupancyDriftMax: null }),
    'yolox+bytetrack': run(6),
  },
};

describe('Evaluation: real footage first', () => {
  it('[EV-07] shows the held-out real results before the synthetic fixtures, with the default marked', async () => {
    renderApp(<Evaluation />, apiFor([
      { match: '/api/v1/evaluation/real', respond: () => json(real) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
    ]));
    const heading = await screen.findByRole('heading', { name: /Accuracy on real footage/ });
    const synthetic = screen.getByRole('heading', { name: /Synthetic regression fixtures \(not real-world accuracy\)/ });
    expect(heading.compareDocumentPosition(synthetic) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const variants = screen.getByRole('table', { name: /26 true entries, 6 true exits/ });
    expect(within(variants).getByText('Person detector + ByteTrack (default)')).toBeInTheDocument();
    expect(within(variants).getByText('0.50')).toBeInTheDocument();
    const clips = screen.getByRole('table', { name: /Per clip/ });
    expect(within(clips).getByText('not marked')).toBeInTheDocument();
    expect(within(clips).getByText('53%')).toBeInTheDocument();
    expect(screen.getByText('abc1234')).toBeInTheDocument();
  });

  it('says how to create real results when there are none', async () => {
    renderApp(<Evaluation />, apiFor([
      { match: '/api/v1/evaluation/real', respond: () => apiError(404, 'not_available') },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
    ]));
    expect(await screen.findByText(/No real-footage results were found/)).toBeInTheDocument();
  });
});
