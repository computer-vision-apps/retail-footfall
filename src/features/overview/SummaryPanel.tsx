import type { ReactNode } from 'react';
import type { Freshness, Source, Summary, Timing } from '../../api/schemas';
import { FreshnessBadge, FreshnessDetail } from '../../components/FreshnessBadge';
import { Kpi } from '../../components/Kpi';
import { StatusMessage } from '../../components/StatusMessage';
import { useContent } from '../../content/context';
import { formatClock, formatMediaTime } from '../../lib/time';
import type { Connection } from '../../lib/useSummary';

interface Props {
  readonly summary: Summary;
  readonly source: Source | undefined;
  readonly connection: Connection;
  /** What the page believes now: the server's freshness, lowered to stale when nothing has arrived for a while. */
  readonly freshness: Freshness;
  readonly silent: boolean;
  readonly onResume: () => void;
  readonly onCorrection?: (() => void) | undefined;
}

const DASH = '—';

function Notices({ summary, onResume, onCorrection }: Pick<Props, 'summary' | 'onResume' | 'onCorrection'>): ReactNode {
  const { t, has } = useContent();
  return (
    <>
      {summary.status === 'FAILED' ? (
        <StatusMessage kind="error">
          {t('summary.failed', { reason: has(`error.${summary.errorCode ?? ''}`) ? t(`error.${summary.errorCode ?? ''}`) : '' })}
        </StatusMessage>
      ) : null}
      {summary.status === 'INTERRUPTED' ? (
        <StatusMessage kind="info" action={{ label: t('session.resume'), onClick: onResume }}>
          {t('summary.interrupted')}
        </StatusMessage>
      ) : null}
      {summary.degraded ? (
        <StatusMessage kind="info">{t('summary.degraded', { frames: summary.unusableFrames })}</StatusMessage>
      ) : null}
      {summary.inconsistentEstimate ? (
        <StatusMessage kind="error" action={onCorrection && { label: t('summary.reviewCorrections'), onClick: onCorrection }}>
          {t('summary.inconsistent')}
        </StatusMessage>
      ) : null}
    </>
  );
}

/** The time per frame with its unit, what it covers and the picture sizes: a bare figure cannot say what it timed. */
function TimingNotes({ timing }: { readonly timing: Timing | null }): ReactNode {
  const { t, formatNumber } = useContent();
  if (timing === null) return null;
  const { frameSize, detectorInput, threads } = timing;
  return (
    <>
      <dl className="meta">
        <div>
          <dt>{t('summary.timing.label')}</dt>
          <dd>{t('summary.timing.value', { median: Math.round(timing.p50), slow: Math.round(timing.p95) })}</dd>
        </div>
      </dl>
      <p className="hint">
        {t('summary.timing.note', {
          width: formatNumber(frameSize.width),
          height: formatNumber(frameSize.height),
        })}
      </p>
      {detectorInput !== null && threads !== null ? (
        <p className="hint">{t('summary.timing.person', { input: detectorInput.width, threads })}</p>
      ) : null}
    </>
  );
}

export function SummaryPanel({
  summary, source, connection, freshness, silent, onResume, onCorrection,
}: Props): ReactNode {
  const { t, locale, formatNumber } = useContent();
  const zone = source?.timezone ?? 'UTC';
  const shown = (value: number): string => (summary.hasData ? formatNumber(value) : DASH);
  const progress = summary.framesTotal ? t('summary.progress', { frame: summary.frameIndex, total: summary.framesTotal }) : DASH;
  const progressNote = summary.framesTotal ? t('summary.progressNote', { time: formatMediaTime(summary.mediaSeconds) }) : undefined;
  const lastCrossing = summary.lastEventMediaSeconds === null
    ? DASH
    : t('meta.clipTime', { time: formatMediaTime(summary.lastEventMediaSeconds) });
  return (
    <section aria-labelledby="summary-heading" className="panel">
      <h2 id="summary-heading">{t('summary.heading')}</h2>
      <FreshnessBadge freshness={freshness} />
      <Notices summary={summary} onResume={onResume} onCorrection={onCorrection} />
      {summary.hasData ? null : <p className="muted">{t('summary.noData')}</p>}
      <dl className="kpis">
        <Kpi label={t('kpi.entered')} value={shown(summary.entered)} />
        <Kpi label={t('kpi.exited')} value={shown(summary.exited)} />
        <Kpi
          label={t('kpi.occupancy')}
          value={shown(summary.occupancyEstimate)}
          note={t('kpi.occupancy.note', { initial: summary.initialOccupancy, adjustments: summary.adjustmentTotal })}
          tone={summary.inconsistentEstimate ? 'warning' : 'normal'}
        />
        <Kpi label={t('kpi.progress')} value={progress} note={progressNote} />
      </dl>
      <FreshnessDetail freshness={freshness} connection={connection} silent={silent} />
      <dl className="meta">
        <div><dt>{t('meta.lastFrame')}</dt><dd>{formatClock(summary.lastFrameAt, zone, locale)}</dd></div>
        <div><dt>{t('meta.lastEvent')}</dt><dd>{lastCrossing}</dd></div>
        <div><dt>{t('meta.model')}</dt><dd>{summary.modelVersion}</dd></div>
        <div><dt>{t('meta.config')}</dt><dd>{t('meta.configValue', { version: summary.configVersion })}</dd></div>
      </dl>
      <TimingNotes timing={summary.timing} />
      <p className="notice">{t('summary.uncertainty')}</p>
    </section>
  );
}
