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

const group = (over: Record<string, unknown>) => ({
  clips: 2, truth: { in: 18, out: 5 }, predicted: { in: 17, out: 7 }, matched: 21, missed: 2, falseCounts: 3,
  entryAbsError: 1, exitAbsError: 2, occupancyDriftMax: 3, meanMota: 0.502, meanIdf1: 0.523, idSwitches: 76,
  labelStates: ['program-derived'], unscored: [], ...over,
});
const source = (author: string, id: string) => ({
  title: id, author, license: 'Pexels License', pageUrl: `https://www.pexels.com/video/${id}/`, sha256: '0'.repeat(64),
  location: id, split: 'test',
});
const grouped = {
  ...real,
  calibration: { name: 'threshold', exploratory: false, revision: '09ab5d39d933', informedBy: [], sha256: 'a'.repeat(64) },
  results: {
    'yolox+bytetrack': {
      ...run(6),
      groups: {
        street: group({}),
        doorway: group({
          clips: 3, truth: { in: 8, out: 1 }, predicted: { in: 3, out: 0 }, matched: 3, missed: 6, falseCounts: 0,
          entryAbsError: 5, exitAbsError: 1, meanMota: null, meanIdf1: null, idSwitches: 0,
          labelStates: ['author-draft'], unscored: ['pexels-39905194', 'pexels-4352807'],
        }),
      },
      clips: [
        {
          clip: 'mot17-04', group: 'street', predicted: { in: 8, out: 4 },
          counting: { entry_truth: 8, exit_truth: 4, missed: 1, falseCounts: 1 },
          provenance: { source: { ...source('MOTChallenge', 'mot17-04'), pageUrl: 'https://motchallenge.net/' },
            labels: { state: 'program-derived', annotator: null, marks: 12 } },
        },
        {
          clip: 'pexels-6641527', group: 'doorway', predicted: { in: 1, out: 0 },
          counting: { entry_truth: 4, exit_truth: 1, missed: 4, falseCounts: 0 },
          provenance: { source: source('Casey Whalen', '6641527'),
            labels: { state: 'author-draft', annotator: 'AI coding assistant', marks: 5 } },
        },
      ],
    },
  },
};

describe('Evaluation: street and doorway results are never pooled', () => {
  const open = async () => {
    renderApp(<Evaluation />, apiFor([
      { match: '/api/v1/evaluation/real', respond: () => json(grouped) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
    ]));
    await screen.findByRole('heading', { name: /Accuracy on real footage/ });
  };

  it('[EV-08] has one table per kind of footage, each with its own true and counted events', async () => {
    await open();
    const street = screen.getByRole('table', { name: /Street footage.*18 true entries, 5 true exits.*2 clips/ });
    const doorway = screen.getByRole('table', { name: /Doorway footage.*8 true entries, 1 true exit.*3 clips/ });
    expect(within(doorway).getByText('3 of 9')).toBeInTheDocument();
    expect(within(street).getByText('21 of 23')).toBeInTheDocument();
    expect(within(doorway).getByText('3 / 0')).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: /26 true entries/ })).not.toBeInTheDocument();
  });

  it('[EV-08] says who made each kind of truth, and which clips were counted but not scored', async () => {
    await open();
    expect(screen.getByText(/marked by the author's assistant and not yet checked by a person/)).toBeInTheDocument();
    expect(screen.getByText(/computed from human-drawn person boxes/)).toBeInTheDocument();
    expect(screen.getByText(/Counted but not scored.*pexels-39905194, pexels-4352807/)).toBeInTheDocument();
  });

  it('[EV-08] names the clip author and links to the clip beside its truth state', async () => {
    await open();
    const clips = screen.getByRole('table', { name: /Per clip/ });
    const row = within(clips).getByText('pexels-6641527').closest('tr') as HTMLElement;
    expect(within(row).getByText('Author draft')).toBeInTheDocument();
    const link = within(row).getByRole('link', { name: /Casey Whalen/ });
    expect(link).toHaveAttribute('href', 'https://www.pexels.com/video/6641527/');
    expect(link).toHaveAttribute('rel', expect.stringContaining('noopener'));
  });

  it('[EV-09] says the counting lines are the ones frozen with the split', async () => {
    await open();
    expect(screen.getByText(/saved before scoring/)).toHaveTextContent(/threshold/);
    expect(screen.queryByText(/Exploratory/)).not.toBeInTheDocument();
  });

  it('[EV-09] labels results exploratory when the lines were moved after failures were seen', async () => {
    const moved = { ...grouped, calibration: { ...grouped.calibration, name: 'outside-08', exploratory: true,
      informedBy: ['pexels-6641527', 'pexels-6641343'] } };
    renderApp(<Evaluation />, apiFor([
      { match: '/api/v1/evaluation/real', respond: () => json(moved) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
    ]));
    const note = await screen.findByText(/Exploratory/);
    expect(note).toHaveTextContent(/pexels-6641527, pexels-6641343/);
    expect(note).toHaveTextContent(/cannot show the placement works on a new door/);
  });
});
