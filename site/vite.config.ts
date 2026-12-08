import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

/**
 * The site is served from a sub-path on GitHub Pages (https://<user>.github.io/agentready/).
 * Override with SITE_BASE=/ for a root deployment or local experiments.
 */
function resolveBase(raw: string | undefined): string {
  const base = raw && raw.trim() !== '' ? raw.trim() : '/agentready/';
  const withLead = base.startsWith('/') || base.startsWith('.') ? base : `/${base}`;
  return withLead.endsWith('/') ? withLead : `${withLead}/`;
}

export default defineConfig({
  base: resolveBase(process.env.SITE_BASE),
  plugins: [react()],
  build: {
    target: 'es2022',
    sourcemap: false,
    chunkSizeWarningLimit: 400,
  },
});
