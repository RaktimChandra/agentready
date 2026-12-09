#!/usr/bin/env node
/* global document */
/**
 * Screenshot every page at desktop and phone widths.
 *
 *   npm run build && npx vite preview --port 4173 &
 *   node scripts/screenshots.mjs [--url http://localhost:4173/agentready/] [--out docs/screenshots]
 *
 * Uses Playwright's Chromium if installed, otherwise a system Chrome (CHROME_PATH or
 * /usr/bin/google-chrome).
 */
import { existsSync, mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

import { chromium } from 'playwright';

const args = process.argv.slice(2);
const arg = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
};
const BASE = arg('--url', 'http://localhost:4173/agentready/');
const OUT = resolve(arg('--out', 'docs/screenshots'));
const ONLY = arg('--only', '');
const THEME = arg('--theme', 'light');

const PAGES = [
  { name: 'overview', hash: '#/' },
  { name: 'leaderboard', hash: '#/leaderboard' },
  { name: 'gates', hash: '#/gates' },
  { name: 'explorer', hash: '#/explorer' },
  { name: 'method', hash: '#/method' },
  { name: 'use-it', hash: '#/use' },
];
const WIDTHS = [
  { label: '1440', width: 1440, height: 900 },
  { label: '390', width: 390, height: 844 },
];

const systemChrome = process.env.CHROME_PATH ?? '/usr/bin/google-chrome';
let browser;
try {
  browser = await chromium.launch();
} catch {
  if (!existsSync(systemChrome)) throw new Error('No Chromium available for screenshots.');
  browser = await chromium.launch({ executablePath: systemChrome });
}

mkdirSync(OUT, { recursive: true });
const errors = [];
for (const w of WIDTHS) {
  const context = await browser.newContext({
    viewport: { width: w.width, height: w.height },
    deviceScaleFactor: 1,
    colorScheme: THEME === 'dark' ? 'dark' : 'light',
    reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  page.on('pageerror', (e) => errors.push(`${w.label} ${page.url()}: ${e.message}`));
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`${w.label} ${page.url()}: ${m.text()}`);
  });
  for (const p of PAGES) {
    if (ONLY && !ONLY.split(',').includes(p.name)) continue;
    await page.goto(`${BASE}${p.hash}`, { waitUntil: 'networkidle' });
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(400);
    const suffix = THEME === 'dark' ? '-dark' : '';
    const file = `${OUT}/${p.name}-${w.label}${suffix}.png`;
    await page.screenshot({ path: file, fullPage: true });
    console.log(file);
  }
  await context.close();
}
await browser.close();
if (errors.length) {
  console.error(`\n${errors.length} browser error(s):\n${errors.join('\n')}`);
  process.exitCode = 1;
}
