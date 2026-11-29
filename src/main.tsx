import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createApiClient } from './api/client';
import { App } from './App';
import { ContentProvider } from './content/ContentProvider';
import { AppProvider } from './state/AppContext';
import './styles/tokens.css';
import './styles/base.css';
import './styles/layout.css';

const root = document.getElementById('root');
if (!root) throw new Error('missing #root element');
const api = createApiClient();

createRoot(root).render(
  <StrictMode>
    <ContentProvider>
      <AppProvider api={api}>
        <App />
      </AppProvider>
    </ContentProvider>
  </StrictMode>,
);