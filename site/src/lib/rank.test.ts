import { describe, expect, it } from 'vitest';

import type { LeaderboardEntry } from '../data/types';
import {
  competitionRanks,
  describeShift,
  filterEntries,
  rankShift,
  sortEntries,
  yearsOf,
} from './rank';

function entry(partial: Partial<LeaderboardEntry> & { id: string }): LeaderboardEntry {
  return {
    name: partial.id,
    org: 'Org',
    date: '2024-01-01',
    kind: 'agent',
    open_weights: false,
    n_instances: 500,
    n_resolved: 0,
    n_ready_resolved: 0,
    resolved: 0,
    resolved_ci: [0, 0],
    mrr: 0,
    mrr_ci: [0, 0],
    ready_given_resolved: 0,
    ready_given_resolved_ci: [0, 0],
    rank_resolved: 1,
    rank_mrr: 1,
    verdicts_resolved: { ready: 0, review: 0, block: 0 },
    gate_fail_rates: {} as LeaderboardEntry['gate_fail_rates'],
    median_score: 0,
    ...partial,
  };
}

const rows = [
  entry({
    id: 'a',
    name: 'Alpha',
    resolved: 0.7,
    mrr: 0.2,
    rank_resolved: 1,
    rank_mrr: 3,
    date: '2025-02-01',
  }),
  entry({
    id: 'b',
    name: 'Bravo',
    resolved: 0.6,
    mrr: 0.3,
    rank_resolved: 2,
    rank_mrr: 1,
    date: '2024-05-01',
  }),
  entry({
    id: 'c',
    name: 'Charlie',
    resolved: 0.5,
    mrr: 0.25,
    rank_resolved: 3,
    rank_mrr: 2,
    kind: 'rag',
    date: '2023-11-01',
  }),
  entry({
    id: 'd',
    name: 'Delta',
    resolved: 0.5,
    mrr: 0.1,
    rank_resolved: 3,
    rank_mrr: 4,
    date: '2024-09-01',
  }),
];

describe('rankShift', () => {
  it('is positive when a submission climbs under MRR', () => {
    expect(rankShift({ rank_resolved: 5, rank_mrr: 2 })).toBe(3);
    expect(rankShift({ rank_resolved: 1, rank_mrr: 28 })).toBe(-27);
    expect(rankShift({ rank_resolved: 4, rank_mrr: 4 })).toBe(0);
  });

  it('describes shifts in words', () => {
    expect(describeShift(1)).toBe('up 1 place');
    expect(describeShift(-3)).toBe('down 3 places');
    expect(describeShift(0)).toBe('same rank');
  });
});

describe('competitionRanks', () => {
  it('gives ties the same, best rank and skips the next', () => {
    expect(competitionRanks([0.7, 0.5, 0.6, 0.5, 0.1])).toEqual([1, 3, 2, 3, 5]);
  });

  it('handles empty input', () => {
    expect(competitionRanks([])).toEqual([]);
  });
});

describe('sortEntries', () => {
  it('sorts numbers in either direction', () => {
    expect(sortEntries(rows, 'mrr', 'desc').map((r) => r.id)).toEqual(['b', 'c', 'a', 'd']);
    expect(sortEntries(rows, 'mrr', 'asc').map((r) => r.id)).toEqual(['d', 'a', 'c', 'b']);
  });

  it('breaks ties by MRR so equal values have a stable order', () => {
    expect(sortEntries(rows, 'resolved', 'desc').map((r) => r.id)).toEqual(['a', 'b', 'c', 'd']);
  });

  it('sorts by rank shift and by text', () => {
    expect(sortEntries(rows, 'shift', 'desc').map((r) => r.id)).toEqual(['b', 'c', 'd', 'a']);
    expect(sortEntries(rows, 'name', 'asc').map((r) => r.name)).toEqual([
      'Alpha',
      'Bravo',
      'Charlie',
      'Delta',
    ]);
  });

  it('does not mutate its input', () => {
    const before = rows.map((r) => r.id);
    sortEntries(rows, 'name', 'desc');
    expect(rows.map((r) => r.id)).toEqual(before);
  });
});

describe('filterEntries', () => {
  it('filters by kind and year', () => {
    expect(filterEntries(rows, { kind: 'rag', year: 'all' }).map((r) => r.id)).toEqual(['c']);
    expect(filterEntries(rows, { kind: 'agent', year: 2024 }).map((r) => r.id)).toEqual(['b', 'd']);
    expect(filterEntries(rows, { kind: 'all', year: 'all' })).toHaveLength(4);
  });

  it('lists the years present', () => {
    expect(yearsOf(rows)).toEqual([2023, 2024, 2025]);
  });
});
