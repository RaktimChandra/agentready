import type { LeaderboardEntry, SubmissionKind } from '../data/types';
import { yearOf } from './format';

/**
 * Places gained when ranking by Merge-Ready Rate instead of % resolved.
 * Positive: the submission climbs. Negative: it falls.
 */
export function rankShift(e: Pick<LeaderboardEntry, 'rank_resolved' | 'rank_mrr'>): number {
  return e.rank_resolved - e.rank_mrr;
}

/** Competition ranking ("1224"): higher values rank first, ties share the best rank. */
export function competitionRanks(values: readonly number[]): number[] {
  const order = values.map((v, i) => ({ v, i })).sort((a, b) => b.v - a.v);
  const ranks = new Array<number>(values.length).fill(0);
  order.forEach(({ v, i }, k) => {
    const prev = order[k - 1];
    ranks[i] = prev && prev.v === v ? (ranks[prev.i] ?? k + 1) : k + 1;
  });
  return ranks;
}

export type SortKey =
  'name' | 'org' | 'date' | 'kind' | 'resolved' | 'mrr' | 'ready_given_resolved' | 'shift';

export type SortDir = 'asc' | 'desc';

/** Natural first direction when a column is chosen: numbers high-to-low, text A-Z, dates newest first. */
export const DEFAULT_DIR: Record<SortKey, SortDir> = {
  name: 'asc',
  org: 'asc',
  kind: 'asc',
  date: 'desc',
  resolved: 'desc',
  mrr: 'desc',
  ready_given_resolved: 'desc',
  shift: 'desc',
};

function keyValue(e: LeaderboardEntry, key: SortKey): number | string {
  return key === 'shift' ? rankShift(e) : e[key];
}

/** Stable sort that breaks ties by MRR then name, so the order never flickers. */
export function sortEntries(
  entries: readonly LeaderboardEntry[],
  key: SortKey,
  dir: SortDir,
): LeaderboardEntry[] {
  const sign = dir === 'asc' ? 1 : -1;
  return [...entries].sort((a, b) => {
    const va = keyValue(a, key);
    const vb = keyValue(b, key);
    let c = 0;
    if (typeof va === 'number' && typeof vb === 'number') c = va - vb;
    else c = String(va).localeCompare(String(vb), 'en');
    if (c !== 0) return sign * c;
    return b.mrr - a.mrr || a.name.localeCompare(b.name, 'en');
  });
}

export interface EntryFilter {
  kind: SubmissionKind | 'all';
  year: number | 'all';
}

export function filterEntries(
  entries: readonly LeaderboardEntry[],
  f: EntryFilter,
): LeaderboardEntry[] {
  return entries.filter(
    (e) =>
      (f.kind === 'all' || e.kind === f.kind) && (f.year === 'all' || yearOf(e.date) === f.year),
  );
}

export function yearsOf(entries: readonly LeaderboardEntry[]): number[] {
  return [...new Set(entries.map((e) => yearOf(e.date)))].sort((a, b) => a - b);
}

/** Describe a shift for screen readers and tooltips. */
export function describeShift(shift: number): string {
  if (shift === 0) return 'same rank';
  const n = Math.abs(shift);
  return `${shift > 0 ? 'up' : 'down'} ${n} place${n === 1 ? '' : 's'}`;
}
