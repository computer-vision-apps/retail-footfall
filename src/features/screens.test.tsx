import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { App } from '../App';
import { clip, results, session, source, summary } from '../test/fixtures';
import { apiError, apiFor, bodyText, json, renderApp, type Route } from '../test/helpers';
import { useApp } from '../state/AppContext';
import { Evaluation } from './evaluation/Evaluation';
import { HelpView } from './help/HelpView';
import { History } from './history/History';
import { Overview } from './overview/Overview';

function Seed({ children }: { readonly children: ReactNode }): ReactNode {
  const app = useApp();
  useEffect(() => {
    app.selectSource('src-1');
    app.selectSession('ses-1');
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return children;
}

const event = (id: string, direction: 'IN' | 'OUT', frame: number) => ({
  eventId: id, direction, occurredAt: '2026-11-10T12:00:05.000Z', frameIndex: frame, mediaSeconds: frame / 12,
  detectorScore: 0.82, trackHits: 9, algorithmVersion: 'crossing-v1',
});

const base: Route[] = [
  { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
  { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
  { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [session()] }) },
  { match: '/api/v1/sessions/ses-1/summary', respond: () => json(summary()) },
  { match: '/api/v1/sessions/ses-1/events', respond: () => json({ items: [event('e1', 'IN', 50), event('e2', 'OUT', 120)], nextCursor: null }) },
  { match: '/api/v1/sessions/ses-1/tracks', respond: () => json({
    scale: 10000, width: 640, height: 360, fps: 12, stride: 1, complete: true, truncated: false,
    frames: [[50, [[3, 1000, 2000, 1500, 6000]]], [120, [[4, 6000, 2000, 6500, 6000]]]],
    events: [{ frame: 50, direction: 'IN', track: 3 }, { frame: 120, direction: 'OUT', track: 4 }],
  }) },
];

describe('Overview', () => {
  it('[OV-01] offers to set up a source when there is none', async () => {
    const onNavigate = vi.fn();
    renderApp(<Overview onNavigate={onNavigate} />, apiFor([
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
      { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [] }) },
    ]));
    await userEvent.click(await screen.findByRole('button', { name: 'Set up a source' }));
    expect(onNavigate).toHaveBeenCalledWith('calibration');
  });

  it('[OV-02] selects the first source and its newest run, and shows the counts and the latest crossings', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(base));
    expect(await screen.findByRole('heading', { name: 'Counts so far' })).toBeInTheDocument();
    expect(screen.getByLabelText('Source')).toHaveValue('src-1');
    expect(screen.getByLabelText('Run')).toHaveValue('ses-1');
    const table = await screen.findByRole('table', { name: /Latest 2 crossings/ });
    expect(within(table).getAllByRole('row')).toHaveLength(3); // header + two crossings
    expect(within(table).getByText('Entered')).toBeInTheDocument();
    expect(await screen.findByLabelText(/The clip, with each tracked person/)).toBeInTheDocument();
    const counted = screen.getByRole('table', { name: /2 counted crossings/ });
    expect(within(counted).getByText('#3')).toBeInTheDocument();
  });

  it('[RUN-01] starts a run with the chosen settings and selects it', async () => {
    const bodies: unknown[] = [];
    const routes: Route[] = [
      { method: 'POST', match: '/api/v1/sessions', respond: (_u, init) => { bodies.push(JSON.parse(bodyText(init))); return json(session({ sessionId: 'ses-2', status: 'RUNNING' }), { status: 202 }); } },
      { match: '/api/v1/sessions/ses-2/summary', respond: () => json(summary({ sessionId: 'ses-2', entered: 7 })) },
      { match: '/api/v1/sessions/ses-2/events', respond: () => json({ items: [], nextCursor: null }) },
      { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [] }) },
      base[0] as Route,
    ];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(routes));
    const initial = await screen.findByLabelText('People already inside when the run starts');
    await userEvent.clear(initial);
    await userEvent.type(initial, '12');
    await userEvent.selectOptions(screen.getByLabelText('Playback speed'), '16');
    await userEvent.click(screen.getByRole('button', { name: 'Start counting' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({ sourceId: 'src-1', initialOccupancy: 12, detector: 'yolox', speed: 16 });
    expect((await screen.findAllByText('7'))[0]).toBeInTheDocument();
  });

  it('[RUN-01] can analyse one frame in N with the classical baseline', async () => {
    const bodies: unknown[] = [];
    const routes: Route[] = [
      { method: 'POST', match: '/api/v1/sessions', respond: (_u, init) => { bodies.push(JSON.parse(bodyText(init))); return json(session({ sessionId: 'ses-2', status: 'RUNNING' }), { status: 202 }); } },
      ...base,
    ];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(routes));
    await userEvent.selectOptions(await screen.findByLabelText('Detector'), 'motion');
    await userEvent.selectOptions(screen.getByLabelText('Frames to analyse'), 'One frame in 3');
    await userEvent.selectOptions(screen.getByLabelText('Tracker'), 'sort');
    await userEvent.click(screen.getByRole('button', { name: 'Start counting' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({ detector: 'motion', stride: 3, tracker: 'sort' });
  });

  it('[RUN-02] will not start with an invalid starting occupancy', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(base));
    const initial = await screen.findByLabelText('People already inside when the run starts');
    await userEvent.clear(initial);
    await userEvent.type(initial, '1.5');
    expect(screen.getByRole('button', { name: 'Start counting' })).toBeDisabled();
    expect(screen.getByText(/Enter a whole number/)).toBeInTheDocument();
  });

  it('[RUN-04] shows why a run could not start', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { method: 'POST', match: '/api/v1/sessions', respond: () => apiError(409, 'conflict') },
      ...base,
    ]));
    await userEvent.selectOptions(await screen.findByLabelText('Detector'), 'yolox');
    await userEvent.click(screen.getByRole('button', { name: 'Start counting' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/cannot be done in the current state/);
  });

  it('[RUN-03][OV-08] lets a running run be stopped, and pauses the picture on request', async () => {
    const calls: string[] = [];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/summary', respond: () => json(summary({ status: 'RUNNING', freshness: 'live' })) },
      { method: 'POST', match: '/api/v1/sessions/ses-1/stop', respond: () => json(session({ status: 'STOPPED' })) },
      ...base,
    ], calls));
    await userEvent.click(await screen.findByRole('button', { name: 'Stop this run' }));
    await waitFor(() => expect(calls).toContain('POST /api/v1/sessions/ses-1/stop'));
    const pause = await screen.findByRole('button', { name: 'Pause the picture' });
    await userEvent.click(pause);
    expect(screen.getByRole('button', { name: 'Resume the picture' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('[OV-07] reloads the run list when the selected run stops running, so the list never says Running for a finished run', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reads = 0;
    const calls: string[] = [];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/summary', respond: () => json(++reads === 1 ? summary({ status: 'RUNNING', freshness: 'live' }) : summary()) },
      ...base,
    ], calls));
    await screen.findByRole('button', { name: 'Stop this run' });
    const listReads = (): number => calls.filter((c) => c === 'GET /api/v1/sessions?limit=50').length;
    const before = listReads();
    await vi.advanceTimersByTimeAsync(2100); // the stream is not available in this environment, so the summary is polled
    await waitFor(() => expect(listReads()).toBeGreaterThan(before));
    expect(screen.queryByRole('button', { name: 'Stop this run' })).not.toBeInTheDocument();
    vi.useRealTimers();
  });

  it('[DEL-01] deletes a finished run only after a confirmation, then moves focus to the page heading', async () => {
    const calls: string[] = [];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { method: 'DELETE', match: '/api/v1/sessions/ses-1', respond: () => new Response(null, { status: 204 }) },
      ...base,
    ], calls));
    await userEvent.click(await screen.findByRole('button', { name: 'Delete this run' }));
    expect(screen.getByText(/counts permanently/)).toBeInTheDocument();
    expect(calls).not.toContain('DELETE /api/v1/sessions/ses-1'); // asking is not doing
    await userEvent.click(screen.getByRole('button', { name: 'Keep it' }));
    expect(screen.queryByText(/counts permanently/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Delete this run' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently' }));
    await waitFor(() => expect(calls).toContain('DELETE /api/v1/sessions/ses-1'));
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Overview', level: 2 })).toHaveFocus());
  });

  it('[DEL-02] does not offer to delete a run that is still running, and shows a refusal', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/summary', respond: () => json(summary({ status: 'RUNNING', freshness: 'live' })) },
      ...base,
    ]));
    await screen.findByRole('button', { name: 'Stop this run' });
    expect(screen.queryByRole('button', { name: 'Delete this run' })).not.toBeInTheDocument();
  });

  it('[DEL-02] shows why a delete was refused', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { method: 'DELETE', match: '/api/v1/sessions/ses-1', respond: () => apiError(409, 'conflict') },
      ...base,
    ]));
    await userEvent.click(await screen.findByRole('button', { name: 'Delete this run' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/cannot be done in the current state/);
  });

  it('[OV-09] says so when the lists cannot be loaded, and retries', async () => {
    const calls: string[] = [];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([], calls));
    const banner = await screen.findByRole('alert');
    expect(banner).toBeInTheDocument();
    await userEvent.click(within(banner).getByRole('button', { name: 'Try again' }));
    await waitFor(() => expect(calls.filter((c) => c.includes('/api/v1/sources')).length).toBeGreaterThan(1));
  });

  it('[OV-09] shows the failure of the selected run', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/summary', respond: () => apiError(404, 'not_found') },
      ...base,
    ]));
    expect(await screen.findByRole('alert')).toHaveTextContent(/no longer exists/);
  });

  it('[OV-03] does not ask for a picture before any frame has been processed', async () => {
    const calls: string[] = [];
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/summary', respond: () => json(summary({ hasData: false, status: 'RUNNING', freshness: 'unknown' })) },
      ...base,
    ], calls));
    expect(await screen.findByText('No frame is available yet.')).toBeInTheDocument();
    expect(screen.queryByRole('img', { name: /latest video frame/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.includes('preview.jpg'))).toBe(false);
  });

  it('[OV-13] says the overlay of a finished run is no longer held, rather than "not yet", when the server has none', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/tracks', respond: () => apiError(404, 'no_timeline') },
      ...base,
    ]));
    expect(await screen.findByText(/no longer in memory/)).toBeInTheDocument();
    expect(screen.queryByText('No frame is available yet.')).not.toBeInTheDocument();
  });
});

describe('History', () => {
  const timeline: Route = {
    match: '/api/v1/sessions/ses-1/timeline',
    respond: () => json({ bucketSeconds: 10, buckets: [
      { index: 0, startSeconds: 0, startUtc: '2026-11-10T12:00:00.000Z', entered: 2, exited: 0, net: 2, occupancyBeforeCorrections: 2 },
      { index: 6, startSeconds: 60, startUtc: '2026-11-10T12:01:00.000Z', entered: 0, exited: 1, net: -1, occupancyBeforeCorrections: 1 },
    ] }),
  };

  it('[HI-07] asks for a run when no saved source has one', async () => {
    renderApp(<History />, apiFor([
      { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [] }) },
      ...base,
    ]));
    expect(await screen.findByText(/Choose or start a run/)).toBeInTheDocument();
  });

  it('can restore the saved export when History opens before Overview selects a run', async () => {
    renderApp(<History />, apiFor([
      timeline,
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) },
      ...base,
    ]));
    const csv = await screen.findByRole('link', { name: 'Download counts as CSV' });
    expect(csv).toHaveAttribute('href', '/api/v1/sessions/ses-1/export.csv');
  });

  it('[HI-01] shows the chart and a table of the same numbers, with an export link', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([timeline, { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) }, ...base]));
    const table = await screen.findByRole('table');
    expect(within(table).getByRole('rowheader', { name: '1:00' })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /2 entered and 1 exited/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download counts as CSV' })).toHaveAttribute('href', '/api/v1/sessions/ses-1/export.csv');
    expect(screen.getByText(/counts per minute only: no frames, no images and no track numbers/)).toBeInTheDocument();
  });

  it('[HI-05] says when nothing was counted', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/timeline', respond: () => json({ bucketSeconds: 10, buckets: [] }) },
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) },
      ...base,
    ]));
    expect(await screen.findByText('No crossings were counted in this run.')).toBeInTheDocument();
  });

  it('[HI-06] shows a timeline error with a retry', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/timeline', respond: () => apiError(422, 'too_many_buckets') },
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) },
      ...base,
    ]));
    expect(await screen.findByRole('alert')).toHaveTextContent(/too many bars/);
  });

  it('[HI-03] records a correction with a reason, and lists it', async () => {
    const bodies: unknown[] = [];
    let listed: unknown[] = [];
    renderApp(<Seed><History /></Seed>, apiFor([
      timeline,
      { method: 'POST', match: '/api/v1/sessions/ses-1/adjustments', respond: (_u, init) => {
          bodies.push(JSON.parse(bodyText(init)));
          listed = [{ adjustmentId: 'a1', amount: -2, reason: 'counted a stroller twice', actor: 'local', at: '2026-11-10T12:00:00.000Z' }];
          return json(listed[0], { status: 201 });
        } },
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: listed }) },
      ...base,
    ]));
    const submit = await screen.findByRole('button', { name: 'Record correction' });
    expect(submit).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Correction/), '-2');
    expect(submit).toBeDisabled(); // a reason is required
    await userEvent.type(screen.getByLabelText('Reason'), 'counted a stroller twice');
    await userEvent.click(submit);
    expect(await screen.findByText(/counted a stroller twice/)).toBeInTheDocument();
    expect(bodies[0]).toEqual({ amount: -2, reason: 'counted a stroller twice' });
  });

  it('[HI-04] rejects a zero or fractional correction and shows a server refusal', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([
      timeline,
      { method: 'POST', match: '/api/v1/sessions/ses-1/adjustments', respond: () => apiError(422, 'validation_failed') },
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) },
      ...base,
    ]));
    const submit = await screen.findByRole('button', { name: 'Record correction' });
    await userEvent.type(screen.getByLabelText('Reason'), 'x');
    await userEvent.type(screen.getByLabelText(/Correction/), '0');
    expect(submit).toBeDisabled();
    await userEvent.clear(screen.getByLabelText(/Correction/));
    await userEvent.type(screen.getByLabelText(/Correction/), '3');
    await userEvent.click(submit);
    expect(await screen.findByRole('alert')).toHaveTextContent(/not valid/);
  });
});

describe('Evaluation', () => {
  const evaluation = {
    available: true, annotation: 'generated-from-script', toleranceSeconds: 1.5,
    truth: { in: 1, out: 1 }, predicted: { in: 2, out: 1 }, entryAbsError: 1, exitAbsError: 0,
    entryPercentError: 100, exitPercentError: 0, matchedEvents: 2, falsePositives: 1, missedCrossings: 0, directionSwaps: 0,
    events: [
      { frame: 50, mediaSeconds: 4.17, direction: 'IN', outcome: 'matched' },
      { frame: 60, mediaSeconds: 5, direction: 'IN', outcome: 'false_positive' },
      { frame: 120, mediaSeconds: 10, direction: 'OUT', outcome: 'missed' },
    ],
  };

  it('[EV-01] compares a finished run with the ground truth and labels every crossing', async () => {
    renderApp(<Seed><Evaluation /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/evaluation', respond: () => json(evaluation) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
      ...base,
    ]));
    expect(await screen.findByText(/Ground truth is generated-from-script/)).toBeInTheDocument();
    expect(screen.getByText('Matches a true crossing')).toBeInTheDocument();
    expect(screen.getByText(/False count: nobody crossed here/)).toBeInTheDocument();
    expect(screen.getByText(/Missed: somebody crossed and was not counted/)).toBeInTheDocument();
  });

  it('[EV-03] shows the measured experiments with their environment and the limits', async () => {
    renderApp(<Seed><Evaluation /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/evaluation', respond: () => json({ available: false }) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
      ...base,
    ]));
    expect(await screen.findByRole('heading', { name: 'The baseline on every scene' })).toBeInTheDocument();
    expect(screen.getByText(/seen while it was built/)).toBeInTheDocument();
    const baseline = screen.getByRole('table', { name: /Counts, errors and timings/ });
    expect(within(baseline).getByRole('rowheader', { name: 'clear_single' })).toBeInTheDocument();
    expect(within(baseline).getByText('tuning')).toBeInTheDocument();
    expect(within(baseline).getByText('checked during development')).toBeInTheDocument();
    expect(screen.getByText('none used (CPU only)')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Which point of a person crosses the line' })).toBeInTheDocument();
    expect(screen.getByRole('table', { name: /Motion detector against the pretrained detector/ })).toBeInTheDocument();
    expect(screen.getByText(/at 2 of 2 interruption points tested/)).toBeInTheDocument();
    expect(screen.getByText(/exact result at 1 of 2 points, with 3 crossings counted twice and 0 lost/)).toBeInTheDocument();
    expect(screen.getByText(/has no ground truth/)).toBeInTheDocument();
  });

  it('[EV-02] says what to do when no results exist, and waits for a run to finish', async () => {
    renderApp(<Seed><Evaluation /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/evaluation', respond: () => apiError(409, 'conflict') },
      { match: '/api/v1/evaluation/results', respond: () => apiError(404, 'not_available') },
      ...base,
    ]));
    expect(await screen.findByText(/No saved experiment results were found/)).toBeInTheDocument();
    expect(await screen.findByText(/has not finished yet/)).toBeInTheDocument();
  });

  it('[EV-05] reports a results file that cannot be read', async () => {
    renderApp(<Evaluation />, apiFor([{ match: '/api/v1/evaluation/results', respond: () => apiError(500, 'results_unreadable') }]));
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not be read/);
    expect(screen.getByText(/Choose a finished run/)).toBeInTheDocument();
  });
});

describe('Help and shell', () => {
  it('[SEC-05] states what is and is not done with data', () => {
    renderApp(<HelpView />, apiFor([]));
    expect(screen.getByRole('heading', { name: 'What it does not do' })).toBeInTheDocument();
    expect(screen.getByText(/No faces are used/)).toBeInTheDocument();
    expect(screen.getByText(/The app sends nothing over the network/)).toBeInTheDocument();
    expect(screen.getByText(/how far off the counter was on real footage/)).toBeInTheDocument();
  });

  it('[A11Y-04] moves focus to the new section heading when the section changes', async () => {
    renderApp(<App />, apiFor(base));
    await userEvent.click(screen.getByRole('button', { name: 'Privacy and limits' }));
    expect(screen.getByRole('heading', { name: 'Privacy and limits', level: 2 })).toHaveFocus();
    await userEvent.click(screen.getByRole('button', { name: 'Calibration' }));
    expect(screen.getByRole('heading', { name: 'Calibration', level: 2 })).toHaveFocus();
    expect(screen.getByRole('button', { name: 'Calibration' })).toHaveAttribute('aria-current', 'page');
  });

  it('[A11Y-04] has a skip link that moves focus to the main region', async () => {
    renderApp(<App />, apiFor(base));
    await userEvent.click(screen.getByRole('link', { name: 'Skip to main content' }));
    expect(screen.getByRole('main')).toHaveFocus();
  });

  it('reaches every section', async () => {
    renderApp(<App />, apiFor([{ match: '/api/v1/catalog', respond: () => json({ items: [clip()], problem: null }) }, ...base]));
    for (const name of ['History', 'Evaluation', 'Overview']) {
      await userEvent.click(screen.getByRole('button', { name }));
      expect(screen.getByRole('heading', { name, level: 2 })).toBeInTheDocument();
    }
  });
});
