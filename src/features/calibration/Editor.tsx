import { useState, type ReactNode } from 'react';
import { ApiError, type Versioned } from '../../api/client';
import type { Clip, Line, Source } from '../../api/schemas';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { validateLine } from '../../lib/geometry';
import { useApp } from '../../state/AppContext';
import { LinePanel, type Notice } from './LinePanel';
import { SamplePanel } from './SamplePanel';
import { saveLine } from './saveLine';

const DEFAULT_LINE: Line = { ax: 0.2, ay: 0.7, bx: 0.8, by: 0.7, entrySide: 'right' };

interface Props {
  readonly clips: readonly Clip[];
  readonly clip: Clip;
  readonly existing: Versioned<Source> | undefined;
  readonly notice: Notice | null;
  readonly onSample: (sampleId: string) => void;
  readonly onNotice: (notice: Notice | null) => void;
  readonly onReload: () => void;
  readonly onOverview: () => void;
}

/**
 * Owns the draft. The parent mounts it with a `key` made of the sample and the line version, so choosing another
 * clip or loading a newer version starts a fresh draft without any effect having to reset state.
 */
export function Editor(props: Props): ReactNode {
  const { t, has } = useContent();
  const { api, selectSource, changed } = useApp();
  const { clip, existing } = props;
  const [line, setLine] = useState<Line>(existing?.value.config.line ?? clip.suggestedLine ?? DEFAULT_LINE);
  const [frame, setFrame] = useState(0);
  const [name, setName] = useState(t('calibration.defaultName'));

  const save = (): void => {
    if (validateLine(line).length > 0) return;
    const input = { existing, sampleId: clip.sampleId, name: name.trim() || t('calibration.defaultName'), line };
    saveLine(api, input).then(
      (saved) => {
        selectSource(saved.value.sourceId);
        changed();
        props.onNotice({ kind: 'success', text: t('calibration.saved', { version: saved.value.configVersion }), conflict: false });
      },
      (failure: unknown) => {
        const conflict = failure instanceof ApiError && failure.status === 412;
        props.onNotice({ kind: 'error', text: conflict ? t('calibration.conflict') : errorText(t, has, failure), conflict });
      },
    );
  };

  const sourceDeleted = (): void => {
    selectSource(null);
    changed();
    document.getElementById('calibration-heading')?.focus(); // the button that was clicked no longer exists
  };

  return (
    <div className="grid-two">
      <SamplePanel api={api} clips={props.clips} clip={clip} frame={frame} line={line}
        onSample={props.onSample} onFrame={setFrame} onLine={setLine} />
      <LinePanel existing={existing?.value} line={line} name={name} notice={props.notice} onName={setName}
        onLine={setLine} onSave={save} onReload={props.onReload} onOverview={props.onOverview}
        onDeleteSource={() => api.deleteSource(existing?.value.sourceId ?? '')} onSourceDeleted={sourceDeleted} />
    </div>
  );
}
