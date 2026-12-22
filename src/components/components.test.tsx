import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { ContentProvider } from '../content/ContentProvider';
import { SummaryPanel } from '../features/overview/SummaryPanel';
import { TimelineChart } from '../features/history/TimelineChart';
import { apiFor, json, renderApp } from '../test/helpers';
import bundled from '../../public/retail-footfall.model.json';
import { source, summary, timing } from '../test/fixtures';
import { ApiError } from '../api/client';
import { FreshnessBadge, FreshnessDetail } from './FreshnessBadge';
import { Kpi } from './Kpi';
import { LanguagePicker } from './LanguagePicker';
import { LoadFailure } from './LoadFailure';
import { MainNav } from './MainNav';
import { StatusMessage } from './StatusMessage';

const api = apiFor([]);
const noop = (): void => undefined;

describe('FreshnessBadge', () => {
  it.each([
    ['live', /Live/, /arriving now/],
    ['stale', /Stale/, /last known counts, not the current traffic/],
    ['final', /Finished/, /final for this run/],
    ['unknown', /Unknown/, /not zero traffic/],
  ] as const)('says %s in words, so colour is never the only cue', (state, title, detail) => {
    renderApp(<><FreshnessBadge freshness={state} /><FreshnessDetail freshness={state} /></>, api);
    expect(screen.getByText(title)).toBeInTheDocument();
    expect(screen.getByText(detail)).toBeInTheDocument();
  });

  it('[OV-06] shows the state of the live connection', () => {
    renderApp(<FreshnessDetail freshness="live" connection="polling" />, api);
    expect(screen.getByText(/checking every two seconds/)).toBeInTheDocument();
  });

  it('shows no connection note when there is none to report', () => {
    renderApp(<FreshnessDetail freshness="final" connection="idle" />, api);
    expect(screen.queryByText(/live feed/i)).not.toBeInTheDocument();
  });
});

describe('Kpi and banners', () => {
  it('shows a label, a value and a caveat', () => {
    render(<dl><Kpi label="Entered" value="3" note="an estimate" tone="warning" /></dl>);
    expect(screen.getByText('Entered')).toBeInTheDocument();
    expect(screen.getByText('an estimate')).toBeInTheDocument();
  });

  it('announces errors assertively and other messages politely', () => {
    render(
      <>
        <StatusMessage kind="error">bad</StatusMessage>
        <StatusMessage kind="info" action={{ label: 'Retry', onClick: noop }}>fine</StatusMessage>
      </>,
    );
    expect(screen.getByRole('alert')).toHaveTextContent('bad');
    expect(screen.getByRole('status')).toHaveTextContent('fine');
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });

  it('renders nothing when there is no error, and a retry when there is', async () => {
    const retry = vi.fn();
    const { rerender } = renderApp(<LoadFailure error={undefined} onRetry={retry} />, api);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    rerender(
      <ContentProvider fetchImpl={() => Promise.resolve(json(bundled))}>
        <LoadFailure error={new ApiError(0, 'network', 'x', 'ref-9')} onRetry={retry} />
      </ContentProvider>,
    );
    expect(screen.getByRole('alert')).toHaveTextContent(/could not be reached/);
    expect(screen.getByRole('alert')).toHaveTextContent('ref-9');
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it('falls back to the generic message for a non-API failure or an unknown code', () => {
    renderApp(<LoadFailure error={new ApiError(500, 'made_up_code', 'x')} onRetry={noop} />, api);
    expect(screen.getByRole('alert')).toHaveTextContent('Something went wrong');
  });
});

describe('navigation', () => {
  it('[A11Y-05] marks the current section with aria-current, not only colour', async () => {
    const onSelect = vi.fn();
    renderApp(<MainNav tabs={['overview', 'help'] as const} active="help" onSelect={onSelect} />, api);
    expect(screen.getByRole('button', { name: 'Privacy and limits' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: 'Overview' })).not.toHaveAttribute('aria-current');
    await userEvent.click(screen.getByRole('button', { name: 'Overview' }));
    expect(onSelect).toHaveBeenCalledWith('overview');
  });

  it('hides the language picker when there is only one language', () => {
    renderApp(<LanguagePicker />, api);
    expect(screen.queryByLabelText('Language')).not.toBeInTheDocument();
  });
});

describe('SummaryPanel', () => {
  const show = (over: Parameters<typeof summary>[0], onResume = noop): void => {
    const value = summary(over);
    renderApp(<SummaryPanel summary={value} source={source()} connection="closed" freshness={value.freshness} silent={false}
      onResume={onResume} />, api);
  };

  it('[OV-02] shows the counts as estimates, with the processing time of the last frame and the clip time of the last crossing', () => {
    show({});
    expect(screen.getByText('Entered').nextElementSibling).toHaveTextContent('3');
    expect(screen.getByText('Estimated occupancy')).toBeInTheDocument();
    expect(screen.getByText(/Every figure here is an estimate/)).toBeInTheDocument();
    expect(screen.getByText('Last frame processed').nextElementSibling).toHaveTextContent(/CST$/);
    expect(screen.getByText('Last crossing (time in the clip)').nextElementSibling).toHaveTextContent('0:11 into the clip');
  });

  it('[OV-11] shows a dash, not 0:00, for the last crossing of a run that has counted none', () => {
    show({ lastEventMediaSeconds: null, lastEventAt: null, entered: 0, exited: 0 });
    expect(screen.getByText('Last crossing (time in the clip)').nextElementSibling).toHaveTextContent('—');
  });

  it('shows progress as a short figure with the clip time as a note, not a sentence inside a tile', () => {
    show({});
    expect(screen.getByText('Progress').nextElementSibling).toHaveTextContent('214 / 215');
    expect(screen.getByText('frames, 0:17 into the clip')).toBeInTheDocument();
  });

  it('[OV-03] shows dashes, never zeros, when no frame has been processed', () => {
    show({ hasData: false, freshness: 'unknown', status: 'RUNNING', entered: 0, exited: 0, occupancyEstimate: 0 });
    expect(screen.getByText('Entered').nextElementSibling).toHaveTextContent('—');
    expect(screen.getByText(/dashes below mean no data, not zero/)).toBeInTheDocument();
  });

  it('[OV-05] explains frames that could not be judged', () => {
    show({ degraded: true, unusableFrames: 36 });
    expect(screen.getByText(/36 frames could not be judged/)).toBeInTheDocument();
    expect(screen.getByText(/may be too low/)).toBeInTheDocument();
  });

  it('[OV-04] raises an alert when the occupancy estimate is impossible, and still shows the number', () => {
    show({ inconsistentEstimate: true, occupancyEstimate: -2 });
    expect(screen.getByRole('alert')).toHaveTextContent(/below zero/);
    expect(screen.getByText('Estimated occupancy').nextElementSibling).toHaveTextContent('-2');
  });

  it('[RUN-07] explains a failed run with the reason', () => {
    show({ status: 'FAILED', errorCode: 'source_unavailable', freshness: 'unknown' });
    expect(screen.getByRole('alert')).toHaveTextContent(/has not been generated/);
  });

  it('[REL-01] offers to resume an interrupted run', async () => {
    const onResume = vi.fn();
    show({ status: 'INTERRUPTED', freshness: 'unknown' }, onResume);
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }));
    expect(onResume).toHaveBeenCalledOnce();
  });

  it('shows a dash for progress when the length is unknown', () => {
    show({ framesTotal: null });
    expect(screen.getByText('Progress').nextElementSibling).toHaveTextContent('—');
  });
});

describe('TimelineChart', () => {
  const bucket = (index: number, entered: number, exited: number) => ({
    index, startSeconds: index * 10, startUtc: '2026-11-10T12:00:00.000Z', entered, exited, net: entered - exited,
    occupancyBeforeCorrections: 0,
  });

  it('[HI-01] describes itself in words with the totals, and says the same numbers are in the table', () => {
    renderApp(<TimelineChart buckets={[bucket(0, 2, 0), bucket(2, 1, 3)]} bucketSeconds={10} />, api);
    expect(screen.getByRole('img')).toHaveAccessibleName(/3 entered and 3 exited/);
    expect(screen.getByRole('img')).toHaveAccessibleName(/same figures are in the table/);
  });

  it('draws a bar for each direction in each bucket', () => {
    const { container } = renderApp(<TimelineChart buckets={[bucket(0, 2, 1), bucket(1, 0, 0)]} bucketSeconds={5} />, api);
    expect(container.querySelectorAll('.bar-in').length).toBeGreaterThanOrEqual(2);
    expect(container.querySelectorAll('.bar-out').length).toBeGreaterThanOrEqual(2);
  });
});

describe('SummaryPanel timing', () => {
  const show = (over: Parameters<typeof summary>[0]): void => {
    const value = summary(over);
    renderApp(<SummaryPanel summary={value} source={source()} connection="closed" freshness={value.freshness}
      silent={false} onResume={noop} />, api);
  };

  it('[OV-16] says what the time per frame covers, its unit, and the picture sizes involved', () => {
    show({});
    expect(screen.getByText('Time per frame').nextElementSibling)
      .toHaveTextContent('112 ms median, 133 ms for the slowest 1 in 20');
    expect(screen.getByText(/detection, tracking and counting together/)).toBeInTheDocument();
    expect(screen.getByText(/frames are 1,?280 × 720 pixels/)).toBeInTheDocument();
    expect(screen.getByText(/looks at a 640 × 640 copy of each frame, using 4 threads/)).toBeInTheDocument();
  });

  it('leaves out the person detector sentence for background subtraction, and the whole row before any frame', () => {
    show({ timing: { ...timing, detectorInput: null, threads: null } });
    expect(screen.queryByText(/640 × 640/)).not.toBeInTheDocument();
    expect(screen.getByText('Time per frame')).toBeInTheDocument();
  });

  it('shows no timing row when the run has not analysed a frame yet', () => {
    show({ timing: null });
    expect(screen.queryByText('Time per frame')).not.toBeInTheDocument();
  });
});
