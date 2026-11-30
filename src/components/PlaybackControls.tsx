import type { ReactNode } from 'react';
import { useContent } from '../content/context';
import { RATES, type Playback } from '../lib/usePlayback';

interface Props {
  readonly playback: Playback;
  readonly idPrefix: string;
  readonly children?: ReactNode;
}

/** Play/pause, frame stepping and speed. Every control is a native button or select, so it works from the keyboard. */
export function PlaybackControls({ playback, idPrefix, children }: Props): ReactNode {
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
      <span className="muted" aria-live="off">
        {t('player.position', { now: time.toFixed(2), total: duration.toFixed(2) })}
      </span>
    </div>
  );
}
