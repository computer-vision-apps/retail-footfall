import type { ReactNode } from 'react';
import type { RealResults as Results, RealRun } from '../../api/schemas';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import { percent } from './aggregate';

const DEFAULT_VARIANT = 'yolox+bytetrack';
const ENV = ['date', 'cpu', 'logicalCores', 'ramGb', 'revision', 'command'] as const;

/** A plain environment fact as text; anything else (a nested record) is not shown. */
const envValue = (value: unknown): string =>
  typeof value === 'string' || typeof value === 'number' ? String(value) : '—';

const fixed = (value: number | null | undefined, digits = 2): string =>
  value === null || value === undefined ? '—' : value.toFixed(digits);

function VariantRow({ name, run }: { readonly name: string; readonly run: RealRun }): ReactNode {
  const { t, has } = useContent();
  const { totals } = run;
  const label = has(`real.variant.${name}`) ? t(`real.variant.${name}`) : name;
  return (
    <tr>
      <th scope="row">{name === DEFAULT_VARIANT ? t('real.default', { name: label }) : label}</th>
      <td className="num">{totals.entryAbsError} / {totals.exitAbsError}</td>
      <td className="num">{totals.missed} / {totals.falseCounts}</td>
      <td className="num">{totals.occupancyDriftMax ?? '—'}</td>
      <td className="num">{fixed(totals.meanMota)}</td>
      <td className="num">{fixed(totals.meanIdf1)}</td>
      <td className="num">{totals.idSwitches}</td>
    </tr>
  );
}

function Variants({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const first = Object.values(results.results)[0];
  const truth = first ? first.totals.truth : { in: 0, out: 0 };
  return (
    <TableScroll label={t('real.variants.caption', { in: truth.in, out: truth.out })}>
      <table>
        <caption>{t('real.variants.caption', { in: truth.in, out: truth.out })}</caption>
        <thead>
          <tr>
            {['variant', 'error', 'missedFalse', 'drift', 'mota', 'idf1', 'idsw'].map((key) => (
              <th scope="col" key={key}>{t(`real.col.${key}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {Object.entries(results.results).map(([name, run]) => <VariantRow key={name} name={name} run={run} />)}
        </tbody>
      </table>
    </TableScroll>
  );
}

function Clips({ run }: { readonly run: RealRun }): ReactNode {
  const { t } = useContent();
  return (
    <TableScroll label={t('real.clips.caption')}>
      <table>
        <caption>{t('real.clips.caption')}</caption>
        <thead>
          <tr>
            {['clip', 'truth', 'counted', 'missedFalse', 'precision', 'recall', 'mota', 'idf1'].map((key) => (
              <th scope="col" key={key}>{t(`real.col.${key}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {run.clips.map((clip) => (
            <tr key={clip.clip}>
              <th scope="row">{clip.clip}</th>
              <td className="num">{clip.counting ? `${clip.counting.entry_truth} / ${clip.counting.exit_truth}` : t('real.noTruth')}</td>
              <td className="num">{clip.predicted.in} / {clip.predicted.out}</td>
              <td className="num">{clip.counting ? `${clip.counting.missed} / ${clip.counting.falseCounts}` : '—'}</td>
              <td className="num">{percent(clip.detector?.precision ?? null)}</td>
              <td className="num">{percent(clip.detector?.recall ?? null)}</td>
              <td className="num">{fixed(clip.tracking?.mota)}</td>
              <td className="num">{fixed(clip.tracking?.idf1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </TableScroll>
  );
}

/** Accuracy on real footage the settings were never tuned on. Shown first, before any synthetic numbers. */
export function RealResults({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const chosen = results.results[DEFAULT_VARIANT];
  return (
    <section className="panel" aria-labelledby="real-heading">
      <h3 id="real-heading">{t('real.heading')}</h3>
      <p>{t('real.intro', { stride: results.stride })}</p>
      <Variants results={results} />
      {chosen ? <Clips run={chosen} /> : null}
      <p className="hint">{t('real.notes')}</p>
      <dl className="meta">
        {ENV.map((key) => (
          <div key={key}><dt>{t(`real.env.${key}`)}</dt><dd>{envValue(results.environment[key])}</dd></div>
        ))}
      </dl>
    </section>
  );
}
