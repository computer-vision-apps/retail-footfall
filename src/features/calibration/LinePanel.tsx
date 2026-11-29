import type { ReactNode } from 'react';
import type { Line, Source } from '../../api/schemas';
import { ConfirmDelete } from '../../components/ConfirmDelete';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { validateLine } from '../../lib/geometry';
import { LineFields } from './LineFields';

export interface Notice {
  readonly kind: 'error' | 'success';
  readonly text: string;
  readonly conflict: boolean;
}

interface Props {
  readonly existing: Source | undefined;
  readonly line: Line;
  readonly name: string;
  readonly notice: Notice | null;
  readonly onName: (name: string) => void;
  readonly onLine: (line: Line) => void;
  readonly onSave: () => void;
  readonly onReload: () => void;
  readonly onOverview: () => void;
  /** Deletes the source being edited (only offered when there is one). */
  readonly onDeleteSource: () => Promise<unknown>;
  readonly onSourceDeleted: () => void;
}

export function LinePanel(props: Props): ReactNode {
  const { t } = useContent();
  const { existing, line, name, notice } = props;
  const invalid = validateLine(line).length > 0;
  return (
    <section className="panel" aria-labelledby="line-heading">
      <h3 id="line-heading">{t('calibration.line')}</h3>
      <p className="muted">
        {existing
          ? t('calibration.editing', { name: existing.name, version: existing.configVersion })
          : t('calibration.creating')}
      </p>
      {existing ? null : (
        <div className="field">
          <label htmlFor="source-name">{t('calibration.name')}</label>
          <input id="source-name" type="text" maxLength={80} value={name} onChange={(e) => props.onName(e.target.value)} />
        </div>
      )}
      <LineFields line={line} onChange={props.onLine} />
      {notice ? (
        <StatusMessage kind={notice.kind}
          action={notice.conflict ? { label: t('calibration.reload'), onClick: props.onReload } : undefined}>
          {notice.text}
        </StatusMessage>
      ) : null}
      <button type="button" className="primary" disabled={invalid} onClick={props.onSave}>
        {existing ? t('calibration.saveChange') : t('calibration.saveNew')}
      </button>
      {notice?.kind === 'success' ? (
        <button type="button" onClick={props.onOverview}>{t('calibration.toOverview')}</button>
      ) : null}
      {existing ? (
        <ConfirmDelete open={t('calibration.delete')} warning={t('calibration.delete.confirm')}
          onConfirm={props.onDeleteSource} onDeleted={props.onSourceDeleted} />
      ) : null}
    </section>
  );
}
