import { fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiFor, renderApp } from '../../test/helpers';
import { Annotate } from './Annotate';
import { addMark, buildTruth, keyCommand, parseTruth, removeMark, toMilliseconds, type Mark } from './marks';

const line = { ax: 0.2, ay: 0.8, bx: 0.8, by: 0.8, entrySide: 'left' as const };

describe('marks', () => {
  it('keeps marks in time order and ignores an exact repeat', () => {
    let marks: Mark[] = [];
    marks = addMark(marks, { time_ms: 2000, direction: 'OUT' });
    marks = addMark(marks, { time_ms: 1000, direction: 'IN' });
    marks = addMark(marks, { time_ms: 1000, direction: 'IN' });
    marks = addMark(marks, { time_ms: 1000, direction: 'OUT' });
    expect(marks).toEqual([
      { time_ms: 1000, direction: 'IN' },
      { time_ms: 1000, direction: 'OUT' },
      { time_ms: 2000, direction: 'OUT' },
    ]);
    expect(removeMark(marks, 1)).toHaveLength(2);
  });

  it('builds a reviewed truth document that parses back', () => {
    const truth = buildTruth({
      clip: ' door-1 ', line, marks: [{ time_ms: 1500, direction: 'IN' }], annotator: ' AB ', method: 'by hand',
      today: '2026-11-29', reviewedByPerson: true,
    });
    expect(truth.clip).toBe('door-1');
    expect(truth.annotation).toMatchObject({ annotator: 'AB', reviewedByPerson: true, confidence: 'medium' });
    expect(parseTruth(JSON.stringify(truth))).toEqual(truth);
  });

  it('refuses anything that is not a truth document', () => {
    expect(parseTruth('not json')).toBeNull();
    expect(parseTruth('{"schemaVersion": 2}')).toBeNull();
  });

  it('maps keys to commands and seconds to whole milliseconds', () => {
    expect(['ArrowLeft', 'ArrowRight', ' ', 'i', 'O', 'x'].map(keyCommand)).toEqual(
      ['back', 'forward', 'toggle', 'in', 'out', null],
    );
    expect(toMilliseconds(1.23456)).toBe(1235);
    expect(toMilliseconds(-1)).toBe(0);
  });
});

describe('Mark crossings page', () => {
  const created: string[] = [];
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => {
      created.push(`blob:${created.length}`);
      return created[created.length - 1] ?? '';
    });
    URL.revokeObjectURL = vi.fn();
    HTMLMediaElement.prototype.pause = vi.fn();
    HTMLMediaElement.prototype.play = vi.fn(() => Promise.resolve());
  });
  afterEach(() => vi.restoreAllMocks());

  const renderPage = () => renderApp(<Annotate />, apiFor([]));

  it('[AN-01] marks crossings from buttons and keys, lists them and removes one', async () => {
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText('Choose a video file to start marking.')).toBeInTheDocument();
    await user.upload(screen.getByLabelText('Video file (MP4 or WebM)'), new File(['x'], 'door.mp4', { type: 'video/mp4' }));
    const video = screen.getByLabelText('The chosen video with the doorway line drawn on it');
    Object.defineProperty(video, 'currentTime', { value: 1.5, writable: true });
    await user.click(screen.getByRole('button', { name: 'Mark entry (I)' }));
    fireEvent.keyDown(screen.getByRole('group', { name: 'Video player for marking crossings' }), { key: 'o' });
    const table = screen.getByRole('table');
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(screen.getByText('Marked OUT at 1.50 s')).toBeInTheDocument();
    await user.click(within(table).getAllByRole('button', { name: 'Remove' })[0] as HTMLElement);
    expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(2);
  });

  it('[AN-02] opens saved marks, then saves them once a clip and name are given', async () => {
    const user = userEvent.setup();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderPage();
    const save = await screen.findByRole('button', { name: 'Save marks file' });
    expect(save).toBeDisabled();
    const truth = buildTruth({ clip: 'door-1', line, marks: [{ time_ms: 900, direction: 'IN' }], annotator: 'x',
      method: 'm', today: '2026-11-29' });
    await user.upload(screen.getByLabelText(/Open saved marks/), new File([JSON.stringify(truth)], 'door-1.truth.json'));
    expect(await screen.findByDisplayValue('door-1')).toBeInTheDocument();
    expect(screen.getByText('0.90 s')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Your name or initials'), 'GS');
    await user.click(save);
    expect(click).toHaveBeenCalledTimes(1);
  });

  it('[AN-03] refuses a file that is not a marks file', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.upload(await screen.findByLabelText(/Open saved marks/), new File(['{}'], 'other.json'));
    expect(await screen.findByText(/not a marks file/)).toBeInTheDocument();
  });

  it('keeps imported draft marks unreviewed when they are only opened and saved', async () => {
    const user = userEvent.setup();
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    renderPage();
    const truth = buildTruth({ clip: 'door-1', line, marks: [], annotator: 'Draft author',
      method: 'frame strip', today: '2026-11-29' });
    await user.upload(await screen.findByLabelText(/Open saved marks/), new File([JSON.stringify(truth)], 'draft.json'));
    await screen.findByDisplayValue('door-1');
    await user.type(screen.getByLabelText('Your name or initials'), 'GS');
    await user.click(screen.getByRole('button', { name: 'Save marks file' }));
    const saved = vi.mocked(URL.createObjectURL).mock.calls.at(-1)?.[0];
    expect(saved).toBeInstanceOf(Blob);
    const text = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => typeof reader.result === 'string' ? resolve(reader.result) : reject(new Error('expected text'));
      reader.onerror = reject;
      reader.readAsText(saved as Blob);
    });
    expect(parseTruth(text)?.annotation.reviewedByPerson).toBe(false);
    const reviewed = screen.getByRole('checkbox', { name: /I checked the complete clip/ });
    expect(reviewed).toBeDisabled();
    await user.upload(screen.getByLabelText('Video file (MP4 or WebM)'), new File(['x'], 'door.mp4', { type: 'video/mp4' }));
    await user.click(reviewed);
    expect(reviewed).toBeChecked();
    await user.click(screen.getByRole('button', { name: 'Mark entry (I)' }));
    expect(reviewed).not.toBeChecked();
  });

  it('steps frames and plays from the player controls', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.upload(await screen.findByLabelText('Video file (MP4 or WebM)'), new File(['x'], 'a.mp4', { type: 'video/mp4' }));
    await user.click(screen.getByRole('button', { name: 'Play' }));
    expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Forward one frame' }));
    fireEvent.keyDown(screen.getByRole('group', { name: 'Video player for marking crossings' }), { key: 'ArrowLeft' });
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();
    await user.selectOptions(screen.getByLabelText('Speed'), '2');
    expect(screen.getByLabelText('Speed')).toHaveValue('2');
  });
});
