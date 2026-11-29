import { useState, type ReactNode } from 'react';
import type { EntrySide, Line } from '../../api/schemas';
import { useContent } from '../../content/context';
import { flipSide, fromPercent, toPercent, validateLine } from '../../lib/geometry';

interface Props {
  readonly line: Line;
  readonly onChange: (line: Line) => void;
}

const FIELDS = [
  ['ax', 'calibration.ax'],
  ['ay', 'calibration.ay'],
  ['bx', 'calibration.bx'],
  ['by', 'calibration.by'],
] as const;

type Key = (typeof FIELDS)[number][0];

interface FieldProps {
  readonly id: string;
  readonly label: string;
  readonly value: number;
  readonly invalid: boolean;
  readonly onValue: (normalized: number) => void;
}

/**
 * A percentage field. While it has focus it shows exactly what was typed (so it can be cleared and retyped, and a
 * half-typed "12." is not rewritten); otherwise it shows the line's current value, which also follows dragging.
 */
function PercentField({ id, label, value, invalid, onValue }: FieldProps): ReactNode {
  const [typed, setTyped] = useState<string | null>(null);
  const change = (text: string): void => {
    setTyped(text);
    const percent = Number(text);
    if (text.trim() !== '' && Number.isFinite(percent)) onValue(fromPercent(percent));
  };
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="number" min={0} max={100} step={0.5} value={typed ?? String(toPercent(value))}
        aria-invalid={invalid} onChange={(e) => change(e.target.value)} onBlur={() => setTyped(null)} />
    </div>
  );
}

/** Numeric entry for the line: the accessible equivalent of dragging, and the way to be precise. */
export function LineFields({ line, onChange }: Props): ReactNode {
  const { t } = useContent();
  const issues = validateLine(line);
  const set = (key: Key) => (normalized: number): void => onChange({ ...line, [key]: normalized });
  return (
    <fieldset className="line-fields">
      <legend>{t('calibration.fields')}</legend>
      {FIELDS.map(([key, label]) => (
        <PercentField key={key} id={`line-${key}`} label={t(label)} value={line[key]} invalid={issues.length > 0}
          onValue={set(key)} />
      ))}
      <div className="field">
        <label htmlFor="entry-side">{t('calibration.entrySide')}</label>
        <select id="entry-side" value={line.entrySide}
          onChange={(e) => onChange({ ...line, entrySide: e.target.value as EntrySide })}>
          <option value="left">{t('calibration.side.left')}</option>
          <option value="right">{t('calibration.side.right')}</option>
        </select>
        <button type="button" onClick={() => onChange({ ...line, entrySide: flipSide(line.entrySide) })}>
          {t('calibration.flip')}
        </button>
      </div>
      {issues.length > 0 ? (
        <p role="alert" className="error-text">{t(`calibration.issue.${issues[0] ?? 'outside_frame'}`)}</p>
      ) : (
        <p className="hint">{t('calibration.lineOk')}</p>
      )}
    </fieldset>
  );
}
