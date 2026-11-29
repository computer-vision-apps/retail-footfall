import type { ReactNode } from 'react';
import type { Results } from '../../api/schemas';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import { percent, restartSummary, variantRows, type Group, type Split } from './aggregate';

const GROUPS: readonly Group[] = ['anchor', 'hysteresis', 'tracker', 'cost', 'detectors'];

const ENV_KEYS = ['date', 'revision', 'os', 'cpu', 'ramGb', 'python', 'opencv', 'gpu', 'command', 'countingSources'] as const;

/** A record value as text. The code fingerprint is shown as each file name with the start of its SHA-256. */
export function envText(value: Results['environment'][string] | undefined): string {
  if (value === undefined) return '—';
  if (typeof value === 'object') {
    return Object.entries(value).map(([file, hash]) => `${file} ${hash.slice(0, 12)}`).join(', ');
  }
  return String(value);
}

function Environment({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  return (
    <dl className="meta">
      {ENV_KEYS.map((key) => (
        <div key={key}><dt>{t(`eval.env.${key}`)}</dt><dd>{envText(results.environment[key])}</dd></div>
      ))}
    </dl>
  );
}

const splitOf = (split: string): Split => (split === 'dev' || split === 'sealed' ? split : 'test');

function Baseline({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  return (
    <TableScroll label={t('eval.baseline.caption')}>
      <table>
        <caption>{t('eval.baseline.caption')}</caption>
        <thead>
          <tr>
            {['scene', 'split', 'truth', 'predicted', 'missed', 'fp', 'swaps', 'drift', 'precision', 'recall', 'idsw', 'unusable', 'p95'].map((key) => (
              <th scope="col" key={key}>{t(`eval.col.${key}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {results.clips.map((clip) => {
            const r = clip.baseline;
            return (
              <tr key={clip.scene}>
                <th scope="row">{clip.scene}</th>
                <td>{t(`eval.split.${splitOf(clip.split)}`)}</td>
                <td className="num">{r.truth.in}/{r.truth.out}</td>
                <td className="num">{r.predicted.in}/{r.predicted.out}</td>
                <td className="num">{r.missedCrossings}</td>
                <td className="num">{r.falsePositives}</td>
                <td className="num">{r.directionSwaps}</td>
                <td className="num">{r.occupancyDriftMax}</td>
                <td className="num">{percent(r.detectorPrecision)}</td>
                <td className="num">{percent(r.detectorRecall)}</td>
                <td className="num">{r.idSwitches}</td>
                <td className="num">{r.unusableFrames}</td>
                <td className="num">{r.totalMsP95.toFixed(1)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </TableScroll>
  );
}

function Variants({ results, group }: { readonly results: Results; readonly group: Group }): ReactNode {
  const { t } = useContent();
  const rows = variantRows(results, group);
  if (rows.length === 0) return null;
  return (
    <TableScroll label={t(`eval.group.${group}`)}>
      <table>
        <caption>{t(`eval.group.${group}`)}</caption>
        <thead>
          <tr>
            <th scope="col">{t('eval.col.variant')}</th>
            <th scope="col">{t('eval.col.devErrors')}</th>
            <th scope="col">{t('eval.col.testErrors')}</th>
            <th scope="col">{t('eval.col.sealedErrors')}</th>
            <th scope="col">{t('eval.col.testMissedFp')}</th>
            <th scope="col">{t('eval.col.sealedMissedFp')}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.variant}>
              <th scope="row" className="mono">{row.variant}</th>
              <td className="num">{row.dev.countError} / {row.dev.truthEvents}</td>
              <td className="num">{row.test.countError} / {row.test.truthEvents}</td>
              <td className="num">{row.sealed.countError} / {row.sealed.truthEvents}</td>
              <td className="num">{row.test.missed} / {row.test.falsePositives}</td>
              <td className="num">{row.sealed.missed} / {row.sealed.falsePositives}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

export function MeasuredResults({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const restart = restartSummary(results);
  return (
    <>
      <section className="panel" aria-labelledby="env-heading">
        <h3 id="env-heading">{t('eval.env.heading')}</h3>
        <Environment results={results} />
      </section>
      <section className="panel" aria-labelledby="baseline-heading">
        <h3 id="baseline-heading">{t('eval.baseline.heading')}</h3>
        <p className="notice">{t('eval.baseline.limits')}</p>
        <Baseline results={results} />
      </section>
      <section className="panel" aria-labelledby="variants-heading">
        <h3 id="variants-heading">{t('eval.variants.heading')}</h3>
        <p className="muted">{t('eval.variants.note')}</p>
        {GROUPS.map((group) => <Variants key={group} results={results} group={group} />)}
      </section>
      <section className="panel" aria-labelledby="restart-heading">
        <h3 id="restart-heading">{t('eval.restart.heading')}</h3>
        <p>{t('eval.restart.replay', { exact: restart.replayExact, total: restart.checkpoints })}</p>
        <p>{t('eval.restart.window', { exact: restart.windowExact, total: restart.checkpoints, doubled: restart.windowDoubleCounted, lost: restart.windowLost })}</p>
      </section>
    </>
  );
}
