# AgentReady site

The static site for the AgentReady study: the leaderboard behind the leaderboard.
Vite, React 18, strict TypeScript and D3 (scales and shapes only); no UI kit; fonts
are self-hosted.

| Page        | Route                          | What it shows                                                                             |
| ----------- | ------------------------------ | ----------------------------------------------------------------------------------------- |
| Overview    | `#/`                           | Headline numbers, verdict mix, the two-leaderboards slope chart, key findings             |
| Leaderboard | `#/leaderboard`                | Sortable, filterable table with MRR intervals and rank shifts (state in the URL)          |
| Gates       | `#/gates`                      | Gate × submission heatmap with gold calibration, gate catalogue, per-repository readiness |
| Explorer    | `#/explorer/:task/:submission` | Agent patch beside the gold patch with findings inline; `j`/`k` or `[`/`]` to step        |
| Method      | `#/method`                     | Data, task reconstruction, calibration, statistics, sensitivity, threats to validity      |
| Use it      | `#/use`                        | CLI, GitHub Action and an example pull-request comment                                    |

## Develop

```sh
npm ci
npm run dev          # http://localhost:5173/agentready/
npm run build        # type-check, then build to dist/
npm run lint         # ESLint (flat config) ; npm run format:check for Prettier
npm test             # Vitest: formatting, ranking, diff parsing, highlighting, colour
```

The deploy path defaults to `/agentready/` (GitHub Pages). Set `SITE_BASE=/` (or any
other path) when building for a different location. Routing uses the URL hash, so no
server rewrite rules are needed.

## Data

The site reads JSON from `public/data/` at runtime; the contract is in
[`DATA_SCHEMA.md`](DATA_SCHEMA.md) and [`src/data/types.ts`](src/data/types.ts).

The files in the repository are **synthetic fixtures** from
`scripts/make-fixtures.mjs` (`npm run fixtures`, seeded and deterministic). While
`summary.json` has `"synthetic": true`, every page carries a "Preview data" notice.

To publish real results:

1. Run the study export so it writes `summary.json`, `leaderboard.json`, `gates.json`,
   `repos.json` and `explorer/` into `site/public/data/` (clear `explorer/` first).
2. Check that `summary.json` has `"synthetic": false`.
3. `npm run build`. No code changes are needed; copy is generated from the data.

## Screenshots

```sh
npm run build && npx vite preview --port 4173 &
npm run screenshots            # writes docs/screenshots/<page>-{1440,390}.png
node scripts/screenshots.mjs --theme dark --out /tmp/dark
```

The script uses Playwright's Chromium when installed and falls back to a system Chrome
(`CHROME_PATH`, default `/usr/bin/google-chrome`).
