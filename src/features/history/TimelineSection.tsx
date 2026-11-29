import type { ReactNode } from 'react';
import type { Bucket } from '../../api/schemas';
import { useContent } from '../../content/context';
import { TableScroll } from '../../components/TableScroll';
import { formatMediaTime } from '../../lib/time';
import { TimelineChart } from './TimelineChart';

interface Props {
  readonly buckets: readonly Bucket[];
  readonly bucketSeconds: number;
}

/** The chart and the table that holds exactly the same numbers. */
export function TimelineSection({ buckets, bucketSeconds }: Props): ReactNode {
  const { t, formatNumber } = useContent();
  return (
    <>
      <TimelineChart buckets={buckets} bucketSeconds={bucketSeconds} />
      <TableScroll label={t('history.tableCaption')}>
        <table>
          <caption>{t('history.tableCaption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('history.from')}</th>
              <th scope="col" className="num">{t('chart.entered')}</th>
              <th scope="col" className="num">{t('chart.exited')}</th>
              <th scope="col" className="num">{t('history.net')}</th>
            </tr>
          </thead>
          <tbody>
            {buckets.map((b) => (
              <tr key={b.index}>
                <th scope="row" className="mono">{formatMediaTime(b.startSeconds)}</th>
                <td className="num">{formatNumber(b.entered)}</td>
                <td className="num">{formatNumber(b.exited)}</td>
                <td className="num">{formatNumber(b.net)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableScroll>
    </>
  );
}
