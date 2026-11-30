import type { ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import type { CrossingEvent } from '../../api/schemas';
import { StatusMessage } from '../../components/StatusMessage';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import { errorText } from '../../lib/errorText';
import { formatClock, formatMediaTime } from '../../lib/time';
import { useResource } from '../../lib/useResource';

const SHOWN = 8;
const FETCH = 500;

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly timeZone: string;
  /** Changes whenever a count changes, so the list reloads then and not on a timer. */
  readonly countKey: number;
}

/** Where the crossing is in the clip; the stored instant only for an event that predates clip times. */
function clipTime(event: CrossingEvent, timeZone: string, locale: string): string {
  if (event.mediaSeconds === null) return formatClock(event.occurredAt, timeZone, locale);
  return formatMediaTime(event.mediaSeconds);
}

export function RecentEvents({ api, sessionId, timeZone, countKey }: Props): ReactNode {
  const { t, has, locale } = useContent();
  const events = useResource((signal) => api.events(sessionId, FETCH, signal), `events:${sessionId}`, countKey);
  const items = events.data ? events.data.items.slice(-SHOWN).reverse() : [];
  return (
    <section aria-labelledby="events-heading" className="panel">
      <h2 id="events-heading">{t('events.heading')}</h2>
      {events.error ? (
        <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: events.reload }}>
          {errorText(t, has, events.error)}
        </StatusMessage>
      ) : null}
      {items.length === 0 && !events.error ? (
        <p className="muted">{events.loading ? t('common.loading') : t('events.empty')}</p>
      ) : null}
      {items.length > 0 ? (
        <TableScroll label={t('events.caption', { shown: items.length })}>
          <table>
            <caption>{t('events.caption', { shown: items.length })}</caption>
            <thead>
              <tr>
                <th scope="col">{t('events.time')}</th>
                <th scope="col">{t('events.direction')}</th>
                <th scope="col" className="num">{t('events.score')}</th>
                <th scope="col" className="num">{t('events.hits')}</th>
                <th scope="col" className="num">{t('events.frame')}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((event) => (
                <tr key={event.eventId}>
                  <td className="mono">{clipTime(event, timeZone, locale)}</td>
                  <td>{t(event.direction === 'IN' ? 'events.in' : 'events.out')}</td>
                  <td className="num">
                    {event.detectorScore === null ? t('events.noScore') : event.detectorScore.toFixed(2)}
                  </td>
                  <td className="num">{event.trackHits ?? t('events.noScore')}</td>
                  <td className="num">{event.frameIndex}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      ) : null}
    </section>
  );
}
