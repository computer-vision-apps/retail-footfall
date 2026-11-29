import { useEffect, useState, type ReactNode } from 'react';
import type { ApiClient } from '../../api/client';
import { useContent } from '../../content/context';

const REFRESH_MS = 600;

interface Props {
  readonly api: ApiClient;
  readonly sessionId: string;
  readonly running: boolean;
  /** True once at least one frame has been processed; before that there is no picture to ask for. */
  readonly ready: boolean;
}

/** The words shown instead of the picture, or null when the picture itself is shown. */
function feedMessageKey(ready: boolean, failed: boolean, running: boolean): string | null {
  if (ready && !failed) return null;
  return running || !ready ? 'feed.empty' : 'feed.gone'; // a finished run without a picture will never get one
}

/**
 * The annotated frame from the counting run. It is a view of what the counter saw, never the source of the
 * counts. Because it updates by itself it has a pause control (WCAG 2.2.2).
 *
 * A failed load is remembered per session. While the run is going the picture is still asked for on every tick
 * (hidden until one arrives), so a run that is resumed after a restart gets its picture back.
 */
export function LiveFeed({ api, sessionId, running, ready }: Props): ReactNode {
  const { t } = useContent();
  const [tick, setTick] = useState(0);
  const [paused, setPaused] = useState(false);
  const [missingFor, setMissingFor] = useState<string | null>(null);
  const failed = missingFor === sessionId; // keyed by session, so changing session needs no reset

  useEffect(() => {
    if (!running || paused) return undefined;
    const timer = setInterval(() => setTick((n) => n + 1), REFRESH_MS);
    return () => clearInterval(timer);
  }, [running, paused]);

  const askForPicture = ready && (running || !failed);
  const messageKey = feedMessageKey(ready, failed, running);
  const message = messageKey ? t(messageKey) : null;
  return (
    <section aria-labelledby="feed-heading" className="panel">
      <h2 id="feed-heading">{t('feed.heading')}</h2>
      <div className="feed-frame">
        {message ? <p className="muted feed-empty">{message}</p> : null}
        {askForPicture ? (
          <img
            src={api.previewUrl(sessionId, tick)}
            alt={t('feed.alt')}
            width={640}
            height={360}
            hidden={failed}
            onError={() => setMissingFor(sessionId)}
            onLoad={() => setMissingFor(null)}
          />
        ) : null}
      </div>
      <p className="muted">{t('feed.caption')}</p>
      {running ? (
        <button type="button" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>
          {paused ? t('feed.resume') : t('feed.pause')}
        </button>
      ) : null}
    </section>
  );
}
