import { useState, type ReactNode } from 'react';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { useApp } from '../../state/AppContext';
import { Editor } from './Editor';
import type { Notice } from './LinePanel';
import { useCalibrationData } from './useCalibrationData';

interface Props {
  readonly onNavigate: (tab: 'overview') => void;
}

export function Calibration({ onNavigate }: Props): ReactNode {
  const { t, has } = useContent();
  const { api, version } = useApp();
  const [chosen, setChosen] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ sampleId: string; value: Notice } | null>(null);
  const data = useCalibrationData(api, chosen, version);
  const { clip } = data;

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
