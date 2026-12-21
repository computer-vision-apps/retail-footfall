import { useEffect, useRef, useState, type ReactNode } from 'react';
import { LanguagePicker } from './components/LanguagePicker';
import { MainNav } from './components/MainNav';
import { StatusMessage } from './components/StatusMessage';
import { useApp } from './state/AppContext';
import { useContent } from './content/context';
import { Annotate } from './features/annotate/Annotate';
import { Calibration } from './features/calibration/Calibration';
import { Evaluation } from './features/evaluation/Evaluation';
import { HelpView } from './features/help/HelpView';
import { History } from './features/history/History';
import { Overview } from './features/overview/Overview';

export type Tab = 'overview' | 'calibration' | 'history' | 'evaluation' | 'annotate' | 'help';
const TABS: readonly Tab[] = ['overview', 'calibration', 'history', 'evaluation', 'annotate', 'help'];

function currentView(tab: Tab, setTab: (tab: Tab) => void): ReactNode {
  switch (tab) {
    case 'overview':
      return <Overview onNavigate={setTab} />;
    case 'calibration':
      return <Calibration onNavigate={setTab} />;
    case 'history':
      return <History />;
    case 'evaluation':
      return <Evaluation />;
    case 'annotate':
      return <Annotate />;
    case 'help':
      return <HelpView />;
  }
}

/** Move focus to the new section's heading when the user switches sections (but not on first load). */
function useFocusHeading(tab: Tab): void {
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    document.getElementById(`${tab}-heading`)?.focus();
  }, [tab]);
}

function ServerNotice(): ReactNode {
  const { t } = useContent();
  const { server: { state, retry } } = useApp();
  if (state.status === 'loading') return <StatusMessage kind="info">{t('server.loading')}</StatusMessage>;
  if (state.status !== 'ready') {
    return (
      <StatusMessage kind="error" action={{ label: t('server.retry'), onClick: retry }}>
        {t('server.unavailable')}
      </StatusMessage>
    );
  }
  if (state.config.mode !== 'demo') return null;
  return <p className="demo-banner" role="note">{t('demo.banner', { minutes: state.config.demoRetentionMinutes ?? 0 })}</p>;
}

export function App(): ReactNode {
  const { t, loadProblem, retryLoad } = useContent();
  const [tab, setTab] = useState<Tab>('overview');
  useFocusHeading(tab);

  return (
    <>
      <a
        className="skip-link"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById('main')?.focus();
        }}
      >
        {t('app.skip')}
      </a>
      <ServerNotice />
      <header className="app-header">
        <div>
          <h1>{t('app.title')}</h1>
          <p className="tagline">{t('app.tagline')}</p>
        </div>
        <LanguagePicker />
      </header>
      <MainNav tabs={TABS} active={tab} onSelect={setTab} />
      <main id="main" tabIndex={-1}>
        {loadProblem ? (
          <StatusMessage kind="error" action={{ label: t('common.retry'), onClick: retryLoad }}>
            {t('content.loadFailed')}
          </StatusMessage>
        ) : null}
        {currentView(tab, setTab)}
      </main>
    </>
  );
}
