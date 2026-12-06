import { fireEvent, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState, type ReactNode } from 'react';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import type { Line } from '../../api/schemas';
import { clip, source } from '../../test/fixtures';
import { apiError, apiFor, bodyText, json, renderApp, type Route } from '../../test/helpers';
import { Calibration } from './Calibration';
import { LineEditor } from './LineEditor';
import { LineFields } from './LineFields';

const door: Line = { ax: 0.6, ay: 0.42, bx: 0.4, by: 0.98, entrySide: 'left' };

function Harness({ initial, spy }: { readonly initial: Line; readonly spy?: (line: Line) => void }): ReactNode {
  const [line, setLine] = useState(initial);
  return (
    <>
      <LineFields line={line} onChange={(next) => { setLine(next); spy?.(next); }} />
      <output data-testid="line">{JSON.stringify(line)}</output>
    </>
  );
}

describe('LineFields', () => {
  it('says the line is valid and explains the arrow', () => {
    renderApp(<Harness initial={door} />, apiFor([]));
    expect(screen.getByText(/The line is valid/)).toBeInTheDocument();
  });

  it('[CAL-02] turns a typed percentage into a normalized position', async () => {
    renderApp(<Harness initial={door} />, apiFor([]));
    const field = screen.getByLabelText('Point A across (%)');
    await userEvent.clear(field);
    await userEvent.type(field, '25.5');
    expect(JSON.parse(screen.getByTestId('line').textContent ?? '{}')).toMatchObject({ ax: 0.255 });
  });

  it('ignores an emptied field instead of turning it into zero', async () => {
    const spy = vi.fn();
    renderApp(<Harness initial={door} spy={spy} />, apiFor([]));
    await userEvent.clear(screen.getByLabelText('Point B down (%)'));
    expect(spy).not.toHaveBeenCalled();
  });

  it('[CAL-03] alerts on an unusable line, with the reason in words', () => {
    renderApp(<Harness initial={{ ...door, bx: 0.6, by: 0.42 }} />, apiFor([]));
    expect(screen.getByRole('alert')).toHaveTextContent(/different places/);
  });

  it('[CAL-06] swaps the inside by button and by select', async () => {
    renderApp(<Harness initial={door} />, apiFor([]));
    await userEvent.click(screen.getByRole('button', { name: 'Swap inside and outside' }));
    expect(screen.getByTestId('line')).toHaveTextContent('"entrySide":"right"');
    await userEvent.selectOptions(screen.getByLabelText('Which side is inside the store'), 'left');
    expect(screen.getByTestId('line')).toHaveTextContent('"entrySide":"left"');
  });
});

describe('LineEditor', () => {
  beforeAll(() => {
    Object.defineProperty(SVGElement.prototype, 'setPointerCapture', { value: vi.fn(), configurable: true });
  });

  const show = (onChange = vi.fn(), line = door) => {
    const view = renderApp(<LineEditor clip={clip()} imageUrl="/x.jpg" line={line} onChange={onChange} />, apiFor([]));
    return { onChange, ...view };
  };

  it('[CAL-09] tells you where to put the line, right beside the editor', () => {
    show();
    const cue = screen.getByText(/visible on both sides of it, about one step in front of the door/);
    expect(cue.closest('.editor')).not.toBeNull();
    expect(cue).toHaveTextContent(/A line on the threshold misses people who vanish into the doorway/);
    const editor = screen.getByRole('group', { name: 'Doorway line editor' });
    expect(editor.getAttribute('aria-describedby')?.split(' ')).toContain(cue.id);
  });

  it('has two labelled, focusable end points that say where they are', () => {
    show();
    const a = screen.getByRole('button', { name: /End point A, 60 percent across and 42 percent down/ });
    const b = screen.getByRole('button', { name: /End point B, 40 percent across and 98 percent down/ });
    expect(a).toHaveAttribute('tabindex', '0');
    expect(b).toHaveAttribute('aria-describedby', 'line-keys-help');
    expect(screen.getByText(/arrow keys to move this end point by one percent/)).toBeInTheDocument();
  });

  it('[CAL-02] moves an end point with the arrow keys, and by five percent with Shift', async () => {
    const { onChange } = show();
    screen.getByRole('button', { name: /End point A/ }).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ ax: 0.61, ay: 0.42 }));
    await userEvent.keyboard('{Shift>}{ArrowUp}{/Shift}');
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ ax: 0.6, ay: 0.37 }));
  });

  it('ignores keys that are not arrows', async () => {
    const { onChange } = show();
    screen.getByRole('button', { name: /End point B/ }).focus();
    await userEvent.keyboard('a{Enter}');
    expect(onChange).not.toHaveBeenCalled();
  });

  it('[CAL-02] drags an end point to the pointer position, clamped to the frame', () => {
    const { onChange } = show();
    const svg = screen.getByRole('group', { name: 'Doorway line editor' });
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 640, height: 360, right: 640, bottom: 360, x: 0, y: 0, toJSON: () => '' });
    fireEvent.pointerDown(screen.getByRole('button', { name: /End point B/ }), { pointerId: 1 });
    fireEvent.pointerMove(svg, { clientX: 320, clientY: 90 });
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ bx: 0.5, by: 0.25 }));
    fireEvent.pointerMove(svg, { clientX: 900, clientY: -40 });
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ bx: 1, by: 0 }));
  });

  it('stops dragging on release and ignores movement when nothing is grabbed', () => {
    const { onChange } = show();
    const svg = screen.getByRole('group', { name: 'Doorway line editor' });
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 640, height: 360, right: 640, bottom: 360, x: 0, y: 0, toJSON: () => '' });
    fireEvent.pointerMove(svg, { clientX: 100, clientY: 100 });
    fireEvent.pointerDown(screen.getByRole('button', { name: /End point A/ }), { pointerId: 1 });
    fireEvent.pointerUp(screen.getByRole('button', { name: /End point A/ }));
    fireEvent.pointerMove(svg, { clientX: 100, clientY: 100 });
    expect(onChange).not.toHaveBeenCalled();
  });

  it('ignores a pointer move when the picture has no size yet', () => {
    const { onChange } = show();
    const svg = screen.getByRole('group', { name: 'Doorway line editor' });
    svg.getBoundingClientRect = () => ({ left: 0, top: 0, width: 0, height: 0, right: 0, bottom: 0, x: 0, y: 0, toJSON: () => '' });
    fireEvent.pointerDown(screen.getByRole('button', { name: /End point A/ }), { pointerId: 1 });
    fireEvent.pointerMove(svg, { clientX: 5, clientY: 5 });
    expect(onChange).not.toHaveBeenCalled();
  });

  it('[CAL-06] draws the entry arrow toward the inside of the store (right and down for this door)', () => {
    const { container } = show();
    const arrow = container.querySelector('.entry-arrow');
    const x1 = Number(arrow?.getAttribute('x1'));
    const x2 = Number(arrow?.getAttribute('x2'));
    expect(x2).toBeGreaterThan(x1);
    expect(screen.getByText('IN')).toBeInTheDocument();
  });
});

const clipRoute: Route = { match: '/api/v1/catalog', respond: () => json({ items: [clip()], problem: null }) };

describe('Calibration screen', () => {
  it('[CAL-01] creates a source from a clip, a name and the line', async () => {
    const bodies: unknown[] = [];
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
      {
        method: 'POST',
        match: '/api/v1/sources',
        respond: (_u, init) => {
          bodies.push(JSON.parse(bodyText(init)));
          return json(source(), { status: 201, headers: { ETag: '"1"' } });
        },
      },
    ]);
    const onNavigate = vi.fn();
    renderApp(<Calibration onNavigate={onNavigate} />, api);
    expect(await screen.findByText(/This clip has no source yet/)).toBeInTheDocument();
    const name = screen.getByLabelText('Name for this source');
    await userEvent.clear(name);
    await userEvent.type(name, 'Back door');
    await userEvent.click(screen.getByRole('button', { name: 'Save as a new source' }));
    expect(await screen.findByText(/Saved as line version 1/)).toBeInTheDocument();
    expect(bodies[0]).toMatchObject({ name: 'Back door', sampleId: 'walk', config: { line: { entrySide: 'right' } } });
    await userEvent.click(screen.getByRole('button', { name: 'Go to the overview' }));
    expect(onNavigate).toHaveBeenCalledWith('overview');
  });

  it('[CAL-04] edits an existing source with the version it was read at', async () => {
    const seen: RequestInit[] = [];
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
      { match: '/api/v1/sources/src-1/line', method: 'PATCH', respond: (_u, init) => { seen.push(init); return json(source({ configVersion: 2 }), { headers: { ETag: '"2"' } }); } },
      { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
    ]);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    expect(await screen.findByText(/Editing the source Front door, line version 1/)).toBeInTheDocument();
    expect(screen.getByLabelText('Point A across (%)')).toHaveValue(60);
    await userEvent.click(screen.getByRole('button', { name: 'Swap inside and outside' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save the changed line' }));
    await waitFor(() => expect(seen).toHaveLength(1));
    expect(new Headers(seen[0]?.headers).get('If-Match')).toBe('"1"');
    expect(JSON.parse(bodyText(seen[0] ?? {}))).toMatchObject({ entrySide: 'right' });
  });

  it('[CAL-05] offers a reload when the source was changed somewhere else (412)', async () => {
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
      { method: 'PATCH', match: '/api/v1/sources/src-1/line', respond: () => apiError(412, 'precondition_failed') },
      { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
    ]);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    await screen.findByText(/Editing the source/);
    await userEvent.click(screen.getByRole('button', { name: 'Save the changed line' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/changed somewhere else after you opened it/);
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument();
  });

  it('[CAL-07] deletes a source only after a confirmation, then shows an empty draft and moves focus to the heading', async () => {
    const calls: string[] = [];
    let deleted = false;
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: deleted ? [] : [source()], nextCursor: null }) },
      { method: 'DELETE', match: '/api/v1/sources/src-1', respond: () => { deleted = true; return new Response(null, { status: 204 }); } },
      { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
    ], calls);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete this source' }));
    expect(screen.getByText(/every run under it permanently/)).toBeInTheDocument();
    expect(calls).not.toContain('DELETE /api/v1/sources/src-1'); // asking is not doing
    await userEvent.click(screen.getByRole('button', { name: 'Keep it' }));
    expect(screen.queryByText(/every run under it permanently/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Delete this source' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently' }));
    await waitFor(() => expect(calls).toContain('DELETE /api/v1/sources/src-1'));
    expect(await screen.findByText(/This clip has no source yet/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Calibration', level: 2 })).toHaveFocus();
  });

  it('[CAL-07] keeps the source and says why when it still has a running session (409)', async () => {
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [source()], nextCursor: null }) },
      { method: 'DELETE', match: '/api/v1/sources/src-1', respond: () => apiError(409, 'conflict') },
      { match: '/api/v1/sources/src-1', respond: () => json(source(), { headers: { ETag: '"1"' } }) },
    ]);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    await userEvent.click(await screen.findByRole('button', { name: 'Delete this source' }));
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/cannot be done in the current state/);
    expect(screen.getByText(/Editing the source Front door/)).toBeInTheDocument();
  });

  it('[CAL-07] does not offer to delete a source that has not been saved yet', async () => {
    renderApp(<Calibration onNavigate={vi.fn()} />, apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
    ]));
    await screen.findByText(/This clip has no source yet/);
    expect(screen.queryByRole('button', { name: 'Delete this source' })).not.toBeInTheDocument();
  });

  it('shows other save failures with the standard wording', async () => {
    const api = apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
      { method: 'POST', match: '/api/v1/sources', respond: () => apiError(429, 'limit_reached') },
    ]);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    await userEvent.click(await screen.findByRole('button', { name: 'Save as a new source' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/limit has been reached/);
  });

  it('[CAL-03] cannot be saved while the line is invalid', async () => {
    renderApp(<Calibration onNavigate={vi.fn()} />, apiFor([
      clipRoute,
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
    ]));
    const field = await screen.findByLabelText('Point B across (%)');
    await userEvent.clear(field);
    await userEvent.type(field, '20');
    await userEvent.clear(screen.getByLabelText('Point B down (%)'));
    await userEvent.type(screen.getByLabelText('Point B down (%)'), '70');
    await userEvent.clear(screen.getByLabelText('Point A across (%)'));
    await userEvent.type(screen.getByLabelText('Point A across (%)'), '20');
    expect(screen.getByRole('button', { name: 'Save as a new source' })).toBeDisabled();
  });

  it('[CAL-08] says so when no clip is available, and when the catalog cannot be loaded', async () => {
    const { unmount } = renderApp(<Calibration onNavigate={vi.fn()} />, apiFor([
      { match: '/api/v1/catalog', respond: () => json({ items: [clip({ available: false })], problem: null }) },
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
    ]));
    expect(await screen.findByText(/No sample clips are available/)).toBeInTheDocument();
    unmount();
    renderApp(<Calibration onNavigate={vi.fn()} />, apiFor([]));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });

  it('switches the clip and starts a fresh draft', async () => {
    const api = apiFor([
      { match: '/api/v1/catalog', respond: () => json({ items: [clip(), clip({ sampleId: 'second', title: 'Second' })], problem: null }) },
      { match: '/api/v1/sources?limit=200', respond: () => json({ items: [], nextCursor: null }) },
    ]);
    renderApp(<Calibration onNavigate={vi.fn()} />, api);
    await userEvent.selectOptions(await screen.findByLabelText('Clip'), 'second');
    expect(screen.getByLabelText('Clip')).toHaveValue('second');
    fireEvent.change(screen.getByLabelText(/Frame to show/), { target: { value: '40' } });
    expect(screen.getByLabelText(/Frame to show/)).toHaveValue('40');
  });
});
