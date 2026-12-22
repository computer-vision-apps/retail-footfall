import type { ReactNode } from 'react';
import { useContent } from '../content/context';
import { RATES, type Playback } from '../lib/usePlayback';

interface Props {
  readonly playback: Playback;
  readonly idPrefix: string;
  /** The browser gave up on the video, so it is no longer being prepared. */
  readonly failed?: boolean;
  readonly children?: ReactNode;
}

/** Play/pause, frame stepping and speed. Every control is a native button or select, so it works from the keyboard. */
export function PlaybackControls({ playback, idPrefix, failed = false, children }: Props): ReactNode {
  const { t } = useContent();
  const { playing, time, duration, rate, toggle, step, setRate } = playback;
  return (
    <div className="playback-controls">
      <button type="button" onClick={() => step(-1)}>{t('player.back')}</button>
      <button type="button" className="primary" aria-pressed={playing} onClick={toggle}>
        {playing ? t('player.pause') : t('player.play')}
      </button>
      <button type="button" onClick={() => step(1)}>{t('player.forward')}</button>
      <label htmlFor={`${idPrefix}-rate`}>{t('player.speed')}</label>
      <select id={`${idPrefix}-rate`} value={rate} onChange={(e) => setRate(Number(e.target.value))}>
        {RATES.map((r) => (
          <option key={r} value={r}>{t('player.rate', { rate: r })}</option>
        ))}
      </select>
      {children}
      {duration > 0 ? (
        <span className="muted" aria-live="off">
          {t('player.position', { now: time.toFixed(2), total: duration.toFixed(2) })}
        </span>
      ) : null}
      {duration === 0 && !failed ? <span className="muted" role="status">{t('player.preparing')}</span> : null}
    </div>
  );
}
