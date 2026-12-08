import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import './styles/fonts';
import './styles/tokens.css';
import './styles/base.css';

function App() {
  return (
    <main className="wrap">
      <h1>AgentReady</h1>
    </main>
  );
}

const root = document.getElementById('root');
if (!root) throw new Error('missing #root');
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
