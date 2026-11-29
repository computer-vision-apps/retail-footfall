import type { ReactNode } from 'react';
import type { Resource } from '../../lib/useResource';
import type { z } from 'zod';
import type { timelineSchema } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { TimelineSection } from './TimelineSection';

interface Props {
  readonly timeline: Resource<z.infer<typeof timelineSchema>>;
  readonly bucketSeconds: number;
}

/** Loading, error, empty and loaded states of the timeline, in one place. */
export function TimelineBody({ timeline, bucketSeconds }: Props): ReactNode {
  const { t, has } = useContent();
  const buckets = timeline.data?.buckets ?? [];
  return (
    <>
      {timeline.error ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: timeline.reload }}>
          {errorText(t, has, timeline.error)}
        </StatusMessage>
      ) : null}
      {timeline.loading ? <p className="muted">{t('common.loading')}</p> : null}
      {timeline.data && buckets.length === 0 ? <p className="muted">{t('history.empty')}</p> : null}
      {buckets.length > 0 ? <TimelineSection buckets={buckets} bucketSeconds={bucketSeconds} /> : null}
    </>
  );
}
