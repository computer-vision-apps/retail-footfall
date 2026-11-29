import type { ReactNode } from 'react';
import { useContent } from '../../content/context';

const SECTIONS = ['what', 'privacy', 'data', 'limits', 'sources'] as const;

/** Plain-language statement of what the app does with data and what it cannot claim. All text is authored content. */
export function HelpView(): ReactNode {
  const { t } = useContent();
  return (
    <>
      <h2 id="help-heading" tabIndex={-1}>{t('help.heading')}</h2>
      {SECTIONS.map((id) => (
        <section className="panel" key={id} aria-labelledby={`help-${id}`}>
          <h3 id={`help-${id}`}>{t(`help.${id}.title`)}</h3>
          <p>{t(`help.${id}.body`)}</p>
        </section>
      ))}
    </>
  );
}
