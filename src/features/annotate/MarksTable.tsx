import type { ReactNode } from 'react';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import type { Mark } from './marks';

interface Props {
  readonly marks: readonly Mark[];
  readonly onSeek: (seconds: number) => void;
  readonly onRemove: (index: number) => void;
}

/** Every mark so far, with buttons to jump to it or remove it. */
export function MarksTable({ marks, onSeek, onRemove }: Props): ReactNode {
  const { t } = useContent();
  if (marks.length === 0) return <p className="muted">{t('annotate.noMarks')}</p>;
  return (
    <TableScroll label={t('annotate.marksLabel')}>
      <table>
        <caption>{t('annotate.marksCaption', { count: marks.length })}</caption>
        <thead>
          <tr>
            <th scope="col">{t('annotate.col.time')}</th>
            <th scope="col">{t('annotate.col.direction')}</th>
            <th scope="col">{t('annotate.col.actions')}</th>
          </tr>
        </thead>
        <tbody>
          {marks.map((mark, index) => (
            <tr key={`${mark.time_ms}-${mark.direction}`}>
              <td>{t('annotate.seconds', { value: (mark.time_ms / 1000).toFixed(2) })}</td>
              <td>{mark.direction === 'IN' ? t('events.in') : t('events.out')}</td>
              <td className="row-actions">
                <button type="button" onClick={() => onSeek(mark.time_ms / 1000)}>{t('annotate.goTo')}</button>
                <button type="button" onClick={() => onRemove(index)}>{t('annotate.remove')}</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}
