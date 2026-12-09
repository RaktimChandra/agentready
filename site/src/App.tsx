import { lazy } from 'react';
import { createHashRouter, RouterProvider } from 'react-router-dom';

import { Shell } from './components/Shell';
import { NotFound } from './pages/NotFound';
import { Overview } from './pages/Overview';

// Hash routing works on GitHub Pages under any base path without a 404 fallback.
// Everything but the landing page is split into its own chunk.
const Leaderboard = lazy(() => import('./pages/Leaderboard'));
const Gates = lazy(() => import('./pages/Gates'));
const Explorer = lazy(() => import('./pages/Explorer'));
const Method = lazy(() => import('./pages/Method'));
const UseIt = lazy(() => import('./pages/UseIt'));

const router = createHashRouter([
  {
    path: '/',
    element: <Shell />,
    children: [
      { index: true, element: <Overview /> },
      { path: 'leaderboard', element: <Leaderboard /> },
      { path: 'gates', element: <Gates /> },
      { path: 'explorer', element: <Explorer /> },
      { path: 'explorer/:instanceId', element: <Explorer /> },
      { path: 'explorer/:instanceId/:submissionId', element: <Explorer /> },
      { path: 'method', element: <Method /> },
      { path: 'use', element: <UseIt /> },
      { path: '*', element: <NotFound /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
