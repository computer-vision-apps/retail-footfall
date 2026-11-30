/**
 * Scenarios found by testing the running app as a user would (QA pass, 2026-11-17). Each test is one user story
 * with its scenario ID from docs/test-scenarios.md, written before its fix and seen to fail first.
 */
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useEffect, useState, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { results, session, source, summary } from '../test/fixtures';
import { apiError, apiFor, json, renderApp, type Route } from '../test/helpers';
import { useApp } from '../state/AppContext';
import { Evaluation } from './evaluation/Evaluation';
import { History } from './history/History';
import { LiveFeed } from './overview/LiveFeed';
import { Overview } from './overview/Overview';

function Seed({ children }: { readonly children: ReactNode }): ReactNode {
  const app = useApp();
  useEffect(() => {
    app.selectSource('src-1');
    app.selectSession('ses-1');
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return children;
}

const crossing = (id: string, direction: 'IN' | 'OUT', frame: number) => ({
  eventId: id, direction, occurredAt: '2026-11-10T12:00:40.000Z', frameIndex: frame, mediaSeconds: frame / 12,
  detectorScore: 0.82, trackHits: 9, algorithmVersion: 'crossing-v1',
});

const base: Route[] = [
  { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
  { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
  { match: '/api/v1/sessions?limit=50', respond: () => json({ items: [session()] }) },
  { match: '/api/v1/sessions/ses-1/summary', respond: () => json(summary()) },
  { match: '/api/v1/sessions/ses-1/events', respond: () => json({ items: [crossing('e2', 'OUT', 120), crossing('e1', 'IN', 50)], nextCursor: null }) },
  { match: /\/api\/v1\/sessions\/ses-1$/, respond: () => json(session()) },
];
const noCorrections: Route = { match: '/api/v1/sessions/ses-1/adjustments', respond: () => json({ items: [] }) };
const noTimeline: Route = { match: '/api/v1/sessions/ses-1/timeline', respond: () => json({ bucketSeconds: 10, buckets: [] }) };

describe('Overview: what the operator sees while a run is going', () => {
  it('[OV-10] the server stops answering during a live run: within seconds the badge says Stale, not Live, and Live returns with the updates', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let reachable = true;
    try {
      renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
        { match: '/api/v1/sessions/ses-1/summary', respond: () => (reachable
          ? json(summary({ status: 'RUNNING', freshness: 'live' }))
          : Promise.reject(new TypeError('Failed to fetch'))) },
        ...base,
      ]));
      expect(await screen.findByText('Live')).toBeInTheDocument();
      reachable = false; // the server process dies; the page is still open
      await vi.advanceTimersByTimeAsync(7000);
      expect(screen.getByText('Stale')).toBeInTheDocument();
      expect(screen.queryByText('Live')).not.toBeInTheDocument();
      expect(screen.getByText(/No update has reached this page/)).toBeInTheDocument();
      reachable = true; // the server is back
      await vi.advanceTimersByTimeAsync(2100);
      await waitFor(() => expect(screen.getByText('Live')).toBeInTheDocument());
    } finally {
      vi.useRealTimers();
    }
  });

  it('[OV-11] a run played faster than real time shows crossings as time into the clip, never later than the last frame', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(base));
    expect(await screen.findByText('Last crossing (time in the clip)')).toBeInTheDocument();
    expect(screen.getByText('0:11 into the clip')).toBeInTheDocument();
    const table = await screen.findByRole('table');
    expect(within(table).getByRole('columnheader', { name: 'Time in the clip' })).toBeInTheDocument();
    expect(within(table).getByText('0:10')).toBeInTheDocument();
    expect(within(table).getByText('0:04')).toBeInTheDocument();
  });

  it('[OV-14] a crossing list that cannot be loaded shows the error and a retry, not an empty table', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sessions/ses-1/events', respond: () => apiError(500, 'internal_error') },
      ...base,
    ]));
    const section = (await screen.findByRole('heading', { name: 'Latest crossings' })).closest('section') as HTMLElement;
    expect(await within(section).findByRole('alert')).toBeInTheDocument();
    expect(within(section).queryByRole('table')).not.toBeInTheDocument();
  });

  it('[OV-12] the wall-clock time says which time zone it is in', async () => {
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor(base));
    const lastFrame = await screen.findByText('Last frame processed');
    expect(lastFrame.nextElementSibling?.textContent).toMatch(/\d{2}:\d{2}:\d{2}\s?[AP]M CST$/);
  });
});

describe('Live picture', () => {
  function Feed(): ReactNode {
    const [running, setRunning] = useState(false);
    return (
      <>
        <button type="button" onClick={() => setRunning(true)}>start again</button>
        <LiveFeed api={apiFor([])} sessionId="ses-1" running={running} ready />
      </>
    );
  }

  it('[OV-13] an interrupted run whose picture was lost says why, and gets its picture back once it is resumed', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { container } = renderApp(<Feed />, apiFor([]));
      fireEvent.error(await screen.findByRole('img', { name: /latest video frame/ }));
      expect(screen.getByText(/No picture is kept for this run/)).toBeInTheDocument();
      expect(screen.queryByText('No frame is available yet.')).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole('button', { name: 'start again' })); // Resume: the run is running again
      await vi.advanceTimersByTimeAsync(700);
      const retry = container.querySelector('img');
      expect(retry).not.toBeNull(); // it keeps asking while the run is going
      fireEvent.load(retry as HTMLImageElement);
      expect(screen.getByRole('img', { name: /latest video frame/ })).toBeVisible();
      expect(screen.queryByText(/No picture is kept/)).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('History: corrections and context', () => {
  it('[HI-08] an invalid correction says what is accepted instead of only greying out the button', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([noTimeline, noCorrections, ...base]));
    const amount = await screen.findByLabelText(/Correction/);
    expect(amount).toHaveAccessibleDescription(/whole number from -1000 to 1000, other than 0/);
    await userEvent.type(screen.getByLabelText('Reason'), 'staff door');
    for (const bad of ['0', '2.5', '1001']) {
      await userEvent.clear(amount);
      await userEvent.type(amount, bad);
      expect(amount).toHaveAttribute('aria-invalid', 'true');
      expect(screen.getByText('Enter a whole number from -1000 to 1000, other than 0.')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Record correction' })).toBeDisabled();
    }
    await userEvent.clear(amount);
    await userEvent.type(amount, '-2');
    expect(amount).toHaveAttribute('aria-invalid', 'false');
    expect(screen.queryByText('Enter a whole number from -1000 to 1000, other than 0.')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Record correction' })).toBeEnabled();
  });

  it('[HI-09] a correction list that cannot be loaded is shown as a failure with a retry, never as "no corrections"', async () => {
    let fail = true;
    renderApp(<Seed><History /></Seed>, apiFor([
      noTimeline,
      { match: '/api/v1/sessions/ses-1/adjustments', respond: () => (fail
        ? apiError(500, 'internal_error')
        : json({ items: [{ adjustmentId: 'a1', amount: 2, reason: 'late opening', actor: 'local', at: '2026-11-10T12:00:00.000Z' }] })) },
      ...base,
    ]));
    const alert = await screen.findByRole('alert');
    expect(screen.queryByText('No corrections have been recorded.')).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/late opening/)).toBeInTheDocument();
  });

  it('[HI-10] the page says which source and which run it is showing', async () => {
    renderApp(<Seed><History /></Seed>, apiFor([noTimeline, noCorrections, ...base]));
    const context = await screen.findByText(/Showing the run of Front door/);
    expect(context).toHaveTextContent(/started Nov 10, 2026/);
    expect(context).toHaveTextContent(/Finished/);
  });
});

describe('Evaluation: context', () => {
  it('[EV-06] the comparison says which run it is about', async () => {
    renderApp(<Seed><Evaluation /></Seed>, apiFor([
      { match: '/api/v1/sessions/ses-1/evaluation', respond: () => json({ available: false }) },
      { match: '/api/v1/evaluation/results', respond: () => json(results()) },
      ...base,
    ]));
    expect(await screen.findByText(/Showing the run of Front door/)).toBeInTheDocument();
  });
});

describe('Hostile input', () => {
  it('[SEC-08] a source name containing HTML is shown as plain text and never becomes markup', async () => {
    const hostile = '<img src=x onerror=alert(1)> & "Back" door';
    renderApp(<Overview onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source({ name: hostile })], nextCursor: null }) },
      ...base,
    ]));
    const picker = await screen.findByLabelText('Source');
    expect(within(picker).getByRole('option', { name: `${hostile} (walk)` })).toBeInTheDocument();
    expect(document.querySelector('img[src="x"]')).toBeNull();
  });
});
