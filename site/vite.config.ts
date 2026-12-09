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
    rolldownOptions: {
      output: {
        // React and the router change rarely: keep them in their own long-cached chunk.
        codeSplitting: {
          groups: [
            {
              name: 'vendor',
              test: /node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/,
            },
          ],
        },
      },
    },
  },
});
