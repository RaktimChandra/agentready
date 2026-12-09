import { Suspense, useEffect, useRef } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';

import { useSummary } from '../data/load';
import { formatDate } from '../lib/format';
import { PreviewRibbon } from './PreviewRibbon';
import { ThemeToggle } from './ThemeToggle';
import './Shell.css';

const NAV = [
  { to: '/', label: 'Overview', end: true },
  { to: '/leaderboard', label: 'Leaderboard' },
  { to: '/gates', label: 'Gates' },
  { to: '/explorer', label: 'Explorer' },
  { to: '/method', label: 'Method' },
  { to: '/use', label: 'Use it' },
];

function useRouteFocus() {
  const { pathname } = useLocation();
  const main = useRef<HTMLElement>(null);
  const first = useRef(true);
  const section = pathname.split('/')[1] ?? '';
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo({ top: 0 });
    main.current?.focus({ preventScroll: true });
  }, [section]);
  return main;
}

export function Shell() {
  const main = useRouteFocus();
  const summary = useSummary();

  return (
    <>
      <a
        className="skip-link"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          main.current?.focus();
        }}
      >
        Skip to content
      </a>
      <PreviewRibbon />
      <header className="masthead">
        <div className="wrap masthead__top">
          <NavLink to="/" className="wordmark" aria-label="AgentReady, home">
            Agent<span>Ready</span>
          </NavLink>
          <p className="masthead__tag">Would a maintainer merge what the agent wrote?</p>
          <ThemeToggle />
        </div>
        <nav className="wrap nav" aria-label="Sections">
          <ul>
            {NAV.map((n) => (
              <li key={n.to}>
                <NavLink to={n.to} end={n.end}>
                  {n.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
      </header>
      <main id="main" ref={main} tabIndex={-1}>
        <Suspense
          fallback={
            <div className="wrap">
              <p className="status">Loading…</p>
            </div>
          }
        >
          <Outlet />
        </Suspense>
      </main>
      <footer className="footer">
        <div className="wrap footer__inner">
          <p>
            <strong>AgentReady</strong> audits public SWE-bench Verified submissions against the
            patches maintainers merged. Code under the MIT licence; predictions and resolved labels
            from the public SWE-bench experiments repository.
          </p>
          {summary.status === 'ready' && (
            <p className="note">
              Data exported {formatDate(summary.data.generated_at, { day: true })} under the{' '}
              {summary.data.policy} policy
              {summary.data.synthetic ? '. These are synthetic preview fixtures.' : '.'}
            </p>
          )}
        </div>
      </footer>
    </>
  );
}
