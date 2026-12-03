import type { ReactNode } from 'react';
import type { RealGroup, RealResults as Results, RealRun } from '../../api/schemas';
import { TableScroll } from '../../components/TableScroll';
import { useContent } from '../../content/context';
import { percent } from './aggregate';

const DEFAULT_VARIANT = 'yolox+bytetrack';
const ENV = ['date', 'cpu', 'logicalCores', 'ramGb', 'revision', 'command'] as const;
const GROUP_ORDER = ['street', 'doorway'] as const;

/** A plain environment fact as text; anything else (a nested record) is not shown. */
const envValue = (value: unknown): string =>
  typeof value === 'string' || typeof value === 'number' ? String(value) : '—';

const fixed = (value: number | null | undefined, digits = 2): string =>
  value === null || value === undefined ? '—' : value.toFixed(digits);

interface VariantRowProps {
  readonly name: string;
  readonly run: RealRun;
  readonly group?: RealGroup;
}

function VariantRow({ name, run, group }: VariantRowProps): ReactNode {
  const { t, has } = useContent();
  const totals = group ?? run.totals;
  const label = has(`real.variant.${name}`) ? t(`real.variant.${name}`) : name;
  return (
    <tr>
      <th scope="row">{name === DEFAULT_VARIANT ? t('real.default', { name: label }) : label}</th>
      <td className="num">{totals.entryAbsError} / {totals.exitAbsError}</td>
      {group ? (
        <>
          <td className="num">{group.predicted.in} / {group.predicted.out}</td>
          <td className="num">{t('real.matched', { matched: group.matched, total: group.truth.in + group.truth.out })}</td>
        </>
      ) : null}
      <td className="num">{totals.missed} / {totals.falseCounts}</td>
      <td className="num">{totals.occupancyDriftMax ?? '—'}</td>
      <td className="num">{fixed(totals.meanMota)}</td>
      <td className="num">{fixed(totals.meanIdf1)}</td>
      <td className="num">{totals.idSwitches}</td>
    </tr>
  );
}

function VariantsTable({ results, caption, group }: {
  readonly results: Results;
  readonly caption: string;
  readonly group?: string;
}): ReactNode {
  const { t } = useContent();
  const keys = group
    ? ['variant', 'error', 'counted', 'matched', 'missedFalse', 'drift', 'mota', 'idf1', 'idsw']
    : ['variant', 'error', 'missedFalse', 'drift', 'mota', 'idf1', 'idsw'];
  const rows = Object.entries(results.results).flatMap(([name, run]) => {
    const picked = group ? run.groups?.[group] : undefined;
    return group && !picked ? [] : [<VariantRow key={name} name={name} run={run} group={picked} />];
  });
  return (
    <TableScroll label={caption}>
      <table>
        <caption>{caption}</caption>
        <thead>
          <tr>{keys.map((key) => <th scope="col" key={key}>{t(`real.col.${key}`)}</th>)}</tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </TableScroll>
  );
}

function GroupSection({ name, results }: { readonly name: string; readonly results: Results }): ReactNode {
  const { t, has } = useContent();
  const run = results.results[DEFAULT_VARIANT] ?? Object.values(results.results)[0];
  const group = run?.groups?.[name];
  if (!group) return null;
  const caption = t(`real.${name}.caption`, { in: group.truth.in, out: group.truth.out, clips: group.clips });
  return (
    <section aria-labelledby={`real-${name}`}>
      <h4 id={`real-${name}`}>{t(`real.${name}.heading`)}</h4>
      <VariantsTable results={results} caption={caption} group={name} />
      {group.labelStates.map((state) => (
        <p className="hint" key={state}>{has(`real.labelNote.${state}`) ? t(`real.labelNote.${state}`) : state}</p>
      ))}
      {group.unscored.length > 0 ? <p className="hint">{t('real.unscored', { clips: group.unscored.join(', ') })}</p> : null}
    </section>
  );
}

function CalibrationNote({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const calibration = results.calibration;
  if (!calibration) return <p className="hint">{t('real.calibration.none')}</p>;
  if (calibration.exploratory) {
    return (
      <p className="notice" role="note">
        {t('real.calibration.exploratory', { name: calibration.name, clips: calibration.informedBy.join(', ') })}
      </p>
    );
  }
  return <p className="hint">{t('real.calibration.settled', { name: calibration.name, revision: calibration.revision.slice(0, 12) })}</p>;
}

type RealClip = RealRun['clips'][number];

function ClipOrigin({ clip }: { readonly clip: RealClip }): ReactNode {
  const { t, has } = useContent();
  const { provenance } = clip;
  const state = provenance?.labels.state;
  return (
    <>
      <td>
        {provenance ? (
          <a href={provenance.source.pageUrl} rel="noopener noreferrer" target="_blank">{provenance.source.author}</a>
        ) : '—'}
      </td>
      <td>{state && has(`real.labelShort.${state}`) ? t(`real.labelShort.${state}`) : '—'}</td>
    </>
  );
}

function ClipRow({ clip }: { readonly clip: RealClip }): ReactNode {
  const { t } = useContent();
  const { counting } = clip;
  return (
    <tr>
      <th scope="row">{clip.clip}</th>
      <ClipOrigin clip={clip} />
      <td className="num">{counting ? `${counting.entry_truth} / ${counting.exit_truth}` : t('real.noTruth')}</td>
      <td className="num">{clip.predicted.in} / {clip.predicted.out}</td>
      <td className="num">{counting ? `${counting.missed} / ${counting.falseCounts}` : '—'}</td>
      <td className="num">{percent(clip.detector?.precision ?? null)}</td>
      <td className="num">{percent(clip.detector?.recall ?? null)}</td>
      <td className="num">{fixed(clip.tracking?.mota)}</td>
      <td className="num">{fixed(clip.tracking?.idf1)}</td>
    </tr>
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
            {['clip', 'source', 'labels', 'truth', 'counted', 'missedFalse', 'precision', 'recall', 'mota', 'idf1'].map((key) => (
              <th scope="col" key={key}>{t(`real.col.${key}`)}</th>
            ))}
          </tr>
        </thead>
        <tbody>{run.clips.map((clip) => <ClipRow key={clip.clip} clip={clip} />)}</tbody>
      </table>
    </TableScroll>
  );
}

function PooledVariants({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const first = Object.values(results.results)[0];
  const truth = first ? first.totals.truth : { in: 0, out: 0 };
  return <VariantsTable results={results} caption={t('real.variants.caption', { in: truth.in, out: truth.out })} />;
}

/** Accuracy on real footage the settings were never tuned on. Shown first, before any synthetic numbers. */
export function RealResults({ results }: { readonly results: Results }): ReactNode {
  const { t } = useContent();
  const chosen = results.results[DEFAULT_VARIANT];
  const grouped = Object.values(results.results).some((run) => run.groups !== undefined);
  return (
    <section className="panel" aria-labelledby="real-heading">
      <h3 id="real-heading">{t('real.heading')}</h3>
      <p>{t('real.intro', { stride: results.stride })}</p>
      <CalibrationNote results={results} />
      {grouped
        ? GROUP_ORDER.map((name) => <GroupSection key={name} name={name} results={results} />)
        : <PooledVariants results={results} />}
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
