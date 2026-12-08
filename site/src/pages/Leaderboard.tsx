import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';

import { CIBar } from '../charts/CIBar';
import { VerdictBar } from '../charts/VerdictBar';
import { ShiftArrow } from '../components/ShiftArrow';
import { ResourceStatus } from '../components/Status';
import { all, useLeaderboard, useSummary } from '../data/load';
import type { LeaderboardEntry, SubmissionKind, Summary } from '../data/types';
import { formatCI, formatDate, formatPercent, formatValue } from '../lib/format';
import {
  DEFAULT_DIR,
  filterEntries,
  rankShift,
  sortEntries,
  yearsOf,
  type SortDir,
  type SortKey,
} from '../lib/rank';
import './Leaderboard.css';

const SORT_KEYS: SortKey[] = [
  'name',
  'org',
  'date',
  'kind',
  'resolved',
  'mrr',
  'ready_given_resolved',
  'shift',
];
const KIND_LABEL: Record<SubmissionKind, string> = { agent: 'Agent', rag: 'RAG' };

function useTableState(years: number[]) {
  const [params, setParams] = useSearchParams();
  const sortParam = params.get('sort') as SortKey | null;
  const sort: SortKey = sortParam && SORT_KEYS.includes(sortParam) ? sortParam : 'mrr';
  const dir: SortDir =
    params.get('dir') === 'asc' ? 'asc' : params.get('dir') === 'desc' ? 'desc' : DEFAULT_DIR[sort];
  const kindParam = params.get('kind');
  const kind: SubmissionKind | 'all' =
    kindParam === 'agent' || kindParam === 'rag' ? kindParam : 'all';
  const yearParam = Number(params.get('year'));
  const year: number | 'all' = years.includes(yearParam) ? yearParam : 'all';

  const update = (patch: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(patch)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };

  return {
    sort,
    dir,
    kind,
    year,
    setSort: (key: SortKey) =>
      update({
        sort: key,
        dir: key === sort ? (dir === 'asc' ? 'desc' : 'asc') : DEFAULT_DIR[key],
      }),
    setKind: (k: SubmissionKind | 'all') => update({ kind: k === 'all' ? null : k }),
    setYear: (y: number | 'all') => update({ year: y === 'all' ? null : String(y) }),
  };
}

export default function Leaderboard() {
  const res = all(useSummary(), useLeaderboard());
  if (res.status !== 'ready') {
    return (
      <div className="wrap">
        <ResourceStatus resource={res} label="leaderboard" />
      </div>
    );
  }
  const [summary, board] = res.data;
  return <LeaderboardBody summary={summary} entries={board.submissions} />;
}

function LeaderboardBody({ summary, entries }: { summary: Summary; entries: LeaderboardEntry[] }) {
  const years = useMemo(() => yearsOf(entries), [entries]);
  const t = useTableState(years);
  const rows = useMemo(
    () => sortEntries(filterEntries(entries, { kind: t.kind, year: t.year }), t.sort, t.dir),
    [entries, t.kind, t.year, t.sort, t.dir],
  );
  const scaleMax = Math.min(
    1,
    Math.ceil(Math.max(...entries.map((e) => e.resolved_ci[1]), 0.1) * 10) / 10,
  );

  const head = (
    key: SortKey,
    label: string,
    opts: { right?: boolean; className?: string } = {},
  ) => {
    const active = t.sort === key;
    return (
      <th
        scope="col"
        className={`${opts.right ? 'r ' : ''}${opts.className ?? ''}`}
        aria-sort={active ? (t.dir === 'asc' ? 'ascending' : 'descending') : 'none'}
      >
        <button
          type="button"
          className={`sorter${active ? ' is-active' : ''}`}
          onClick={() => t.setSort(key)}
        >
          {label}
          <span className="sorter__mark" aria-hidden="true">
            {active ? (t.dir === 'asc' ? '↑' : '↓') : ''}
          </span>
        </button>
      </th>
    );
  };

  return (
    <>
      <header className="wrap page-head">
        <span className="kicker">Leaderboard</span>
        <h1>The leaderboard behind the leaderboard</h1>
        <p className="lede">
          Each submission’s share of tasks resolved, as the public leaderboard reports it, next to
          the share it resolved with a patch that passes every gate. Pooled over all submissions,
          the Merge-Ready Rate is{' '}
          <strong className="num">{formatPercent(summary.headline.mrr.value)}</strong> against{' '}
          <strong className="num">{formatPercent(summary.headline.resolved_rate.value)}</strong>{' '}
          resolved.
        </p>
      </header>

      <section className="wrap" aria-labelledby="table-h">
        <h2 id="table-h" className="visually-hidden">
          All submissions
        </h2>
        <div className="controls" role="group" aria-label="Filter submissions">
          <div>
            <span className="control-label" id="kind-l">
              Kind
            </span>
            <div className="seg" role="group" aria-labelledby="kind-l">
              {(['all', 'agent', 'rag'] as const).map((k) => (
                <button
                  key={k}
                  type="button"
                  aria-pressed={t.kind === k}
                  onClick={() => t.setKind(k)}
                >
                  {k === 'all' ? 'All' : k === 'agent' ? 'Agents' : 'RAG baselines'}
                </button>
              ))}
            </div>
          </div>
          <div>
            <span className="control-label" id="year-l">
              Released
            </span>
            <div className="seg" role="group" aria-labelledby="year-l">
              <button
                type="button"
                aria-pressed={t.year === 'all'}
                onClick={() => t.setYear('all')}
              >
                Any year
              </button>
              {years.map((y) => (
                <button
                  key={y}
                  type="button"
                  aria-pressed={t.year === y}
                  onClick={() => t.setYear(y)}
                >
                  {y}
                </button>
              ))}
            </div>
          </div>
          <p className="controls__count note" aria-live="polite">
            {rows.length} of {entries.length} submissions
          </p>
        </div>

        <div className="lb-legend note" aria-hidden="true">
          <span className="lb-legend__item">
            <i className="lb-legend__sw lb-legend__sw--context" /> % resolved
          </span>
          <span className="lb-legend__item">
            <i className="lb-legend__sw lb-legend__sw--value" /> Merge-Ready Rate
          </span>
          <span className="lb-legend__item">
            <i className="lb-legend__sw lb-legend__sw--ci" /> 95% interval
          </span>
          <span>Scale 0–{formatPercent(scaleMax)}</span>
        </div>

        <div className="lb-scroll" tabIndex={0} role="region" aria-labelledby="table-cap">
          <table className="datatable lb">
            <caption id="table-cap" className="visually-hidden">
              Submissions with % resolved, Merge-Ready Rate and 95% intervals, share of resolved
              patches that are ready, and rank change. Column headers sort the table.
            </caption>
            <thead>
              <tr>
                <th scope="col" className="r lb__rank">
                  <span className="visually-hidden">Rank by Merge-Ready Rate</span>
                  <span aria-hidden="true">#</span>
                </th>
                {head('name', 'Submission', { className: 'lb__name' })}
                {head('date', 'Released', { className: 'lb__wide' })}
                {head('kind', 'Kind', { className: 'lb__wide' })}
                {head('resolved', 'Resolved', { right: true })}
                {head('mrr', 'Merge-ready', { right: true })}
                <th scope="col" className="lb__chart">
                  <span className="visually-hidden">Interval chart</span>
                </th>
                {head('ready_given_resolved', 'Ready if resolved', { right: true })}
                {head('shift', 'Rank shift', { right: true })}
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id}>
                  <td className="r num lb__rank">{e.rank_mrr}</td>
                  <th scope="row" className="lb__name">
                    <span className="lb__sub">{e.name}</span>
                    <span className="lb__org">
                      {e.org}
                      {e.open_weights && <span className="tag">open weights</span>}
                    </span>
                    <span className="lb__org lb__narrow" aria-hidden="true">
                      {KIND_LABEL[e.kind]} · {formatDate(e.date)}
                    </span>
                  </th>
                  <td className="num lb__date lb__wide">{formatDate(e.date)}</td>
                  <td className="lb__wide">{KIND_LABEL[e.kind]}</td>
                  <td className="r num" title={`95% CI ${formatCI(e.resolved_ci)}`}>
                    {formatPercent(e.resolved)}
                  </td>
                  <td className="r num lb__mrr">
                    <span title={`95% CI ${formatCI(e.mrr_ci)}`}>{formatPercent(e.mrr)}</span>
                    <span className="visually-hidden">, 95% CI {formatCI(e.mrr_ci)}</span>
                  </td>
                  <td className="lb__chart">
                    <CIBar value={e.mrr} ci={e.mrr_ci} context={e.resolved} max={scaleMax} />
                  </td>
                  <td className="r num lb__rgr">
                    <span>{formatPercent(e.ready_given_resolved)}</span>
                    <VerdictBar compact shares={e.verdicts_resolved} />
                  </td>
                  <td className="r">
                    <ShiftArrow shift={rankShift(e)} />
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={9} className="lb__empty">
                    No submissions match these filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="lb-notes note">
          <p>
            <strong>#</strong> is the rank by Merge-Ready Rate. <strong>Rank shift</strong> is the
            number of places a submission gains (▲) or loses (▼) when the table is ranked by
            Merge-Ready Rate instead of % resolved. <strong>Ready if resolved</strong> is the share
            of its resolved patches that pass every gate; the small bar beneath splits them into
            ready, review and block. Intervals are {Math.round(summary.study.ci_level * 100)}%
            bootstrap intervals over {summary.study.bootstrap_resamples.toLocaleString('en-US')}{' '}
            resamples of tasks.
          </p>
          <p>
            Across submissions, the rankings agree with Kendall’s τ ={' '}
            {formatValue(summary.headline.kendall_tau.value, 'tau')}; the median submission moves{' '}
            {summary.headline.median_abs_rank_shift} places.
          </p>
        </div>
      </section>
    </>
  );
}
