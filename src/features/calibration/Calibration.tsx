import { useState, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { Clip, ServerConfig } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useResource } from '../../lib/useResource';
import { useApp } from '../../state/AppContext';
import { CameraPanel } from './CameraPanel';
import { Editor } from './Editor';
import { UploadPanel } from './UploadPanel';
import type { Notice } from './LinePanel';
import { useCalibrationData } from './useCalibrationData';

interface Props {
  readonly onNavigate: (tab: 'overview') => void;
}

interface PanelProps {
  readonly api: ApiClient;
  readonly config: ServerConfig | undefined;
  readonly onAdded: (clip: Clip) => void;
}

/** Upload a video or use a camera, when this server allows it. */
function NewSourcePanels({ api, config, onAdded }: PanelProps): ReactNode {
  if (!config) return null;
  return (
    <>
      {config.uploads ? (
        <UploadPanel api={api} onUploaded={onAdded} maxSeconds={config.maxUploadSeconds}
          maxBytes={config.maxUploadBytes} />
      ) : null}
      {config.cameras ? (
        <CameraPanel api={api} maxMinutes={Math.round(config.cameraMaxSeconds / 60)} onAdded={onAdded} />
      ) : null}
    </>
  );
}

export function Calibration({ onNavigate }: Props): ReactNode {
  const { t, has } = useContent();
  const { api, version } = useApp();
  const [chosen, setChosen] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ sampleId: string; value: Notice } | null>(null);
  const data = useCalibrationData(api, chosen, version);
  const server = useResource((signal) => api.config(signal), 'config');
  const { clip } = data;
  const added = (newClip: Clip): void => {
    setChosen(newClip.sampleId);
    data.reload();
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
      <NewSourcePanels api={api} config={server.data} onAdded={added} />
      {data.ready && clip ? (
        <Editor
          key={`${clip.sampleId}:${data.existing?.value.configVersion ?? 'new'}`}
          clips={data.clips}
          clip={clip}
          existing={data.existing}
          notice={notice?.sampleId === clip.sampleId ? notice.value : null}
          onSample={setChosen}
          onNotice={(value) => setNotice(value ? { sampleId: clip.sampleId, value } : null)}
          onReload={data.reloadSource}
          onOverview={() => onNavigate('overview')}
        />
      ) : null}
    </>
  );
}
