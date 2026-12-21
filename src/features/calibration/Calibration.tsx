import { useState, type ReactNode } from 'react';
import type { Clip, ServerConfig } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';
import { CameraPanel } from './CameraPanel';
import { Editor } from './Editor';
import { UploadPanel } from './UploadPanel';
import type { Notice } from './LinePanel';
import { useCalibrationData } from './useCalibrationData';

interface Props {
  readonly onNavigate: (tab: 'overview') => void;
}

function NewSourcePanels({ config, onAdded }: {
  config: ServerConfig | undefined;
  onAdded: (clip: Clip) => void;
}): ReactNode {
  if (!config) return null;
  return (
    <>
      {config.uploads ? <UploadPanel config={config} onUploaded={onAdded} /> : null}
      {config.cameras ? <CameraPanel config={config} onAdded={onAdded} /> : null}
    </>
  );
}

function useClipSelection(config: ServerConfig | undefined) {
  const [selection, setSelection] = useState<{ id: string; cameraPolicy?: ServerConfig | undefined } | null>(null);
  const chosen = selection && (!selection.cameraPolicy || selection.cameraPolicy === config) ? selection.id : null;
  return {
    chosen,
    select: (id: string, camera: boolean) => setSelection({ id, cameraPolicy: camera ? config : undefined }),
  };
}

export function Calibration({ onNavigate }: Props): ReactNode {
  const { t, has } = useContent();
  const { api, version, server: { config } } = useApp();
  const { chosen, select } = useClipSelection(config);
  const [notice, setNotice] = useState<{ sampleId: string; value: Notice } | null>(null);
  const data = useCalibrationData(api, chosen, version, config?.cameras === true);
  const { clip } = data;
  const added = (newClip: Clip): void => {
    select(newClip.sampleId, newClip.kind === 'camera');
    data.reload();
  };
  const selectClip = (id: string): void => {
    const camera = data.clips.some((clip) => clip.sampleId === id && clip.kind === 'camera');
    select(id, camera);
  };

  return (
    <>
      <h2 id="calibration-heading" tabIndex={-1}>{t('calibration.heading')}</h2>
      <p>{t('calibration.intro')}</p>
      {data.error ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: data.reload }}>
          {errorText(t, has, data.error)}
        </StatusMessage>
      ) : null}
      {data.noClips ? <StatusMessage kind="info">{t('calibration.noClips')}</StatusMessage> : null}
      <NewSourcePanels key={JSON.stringify(config)} config={config} onAdded={added} />
      {data.ready && clip ? (
        <Editor
          key={`${clip.sampleId}:${data.existing?.value.configVersion ?? 'new'}`}
          clips={data.clips}
          clip={clip}
          existing={data.existing}
          notice={notice?.sampleId === clip.sampleId ? notice.value : null}
          onSample={selectClip}
          onNotice={(value) => setNotice(value ? { sampleId: clip.sampleId, value } : null)}
          onReload={data.reloadSource}
          onOverview={() => onNavigate('overview')}
        />
      ) : null}
    </>
  );
}
