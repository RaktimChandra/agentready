import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

function App() {
  return <h1>AgentReady</h1>;
}

const root = document.getElementById('root');
if (!root) throw new Error('missing #root');
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
