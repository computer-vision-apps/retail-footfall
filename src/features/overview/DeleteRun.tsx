import type { ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import { ConfirmDelete } from '../../components/ConfirmDelete';
import { useContent } from '../../content/context';

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly onDeleted: () => void;
}

/** Deleting a run removes its counts for good, so it asks first. */
export function DeleteRun({ api, sessionId, onDeleted }: Props): ReactNode {
  const { t } = useContent();
  return (
    <ConfirmDelete
      open={t('session.delete')}
      warning={t('session.delete.confirm')}
      onConfirm={() => api.deleteSession(sessionId)}
      onDeleted={onDeleted}
    />
  );
}
