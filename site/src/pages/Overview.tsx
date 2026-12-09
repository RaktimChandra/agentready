import { quantile } from 'd3-array';
import { Link } from 'react-router-dom';

import { SlopeChart } from '../charts/SlopeChart';
import { VerdictBar } from '../charts/VerdictBar';
import { ResourceStatus } from '../components/Status';
import { StatFigure } from '../components/StatFigure';
import { Template } from '../components/Template';
import { all, useGates, useLeaderboard, useSummary } from '../data/load';
import type { GateInfo, LeaderboardEntry, Summary, Verdict } from '../data/types';
import { formatCI, formatInteger, formatPercent, formatValue } from '../lib/format';
import { describeShift, rankShift } from '../lib/rank';
import { numberWord, ordinal } from '../lib/words';
import './Overview.css';

export function Overview() {
  const res = all(useSummary(), useLeaderboard(), useGates());
  if (res.status !== 'ready') {
    return (
      <div className="wrap">
        <ResourceStatus resource={res} label="study summary" />
      </div>
    );
  }
  const [summary, board, gates] = res.data;
  return <OverviewBody summary={summary} entries={board.submissions} gates={gates.gates} />;
}

function pooledVerdicts(entries: LeaderboardEntry[]): Record<Verdict, number> {
  const n = entries.reduce((a, e) => a + e.n_resolved, 0) || 1;
  const sum = (v: Verdict) =>
    entries.reduce((a, e) => a + e.verdicts_resolved[v] * e.n_resolved, 0) / n;
  return { ready: sum('ready'), review: sum('review'), block: sum('block') };
}

function OverviewBody({
  summary,
  entries,
  gates,
}: {
  summary: Summary;
  entries: LeaderboardEntry[];
  gates: GateInfo[];
}) {
  const gateTitles = Object.fromEntries(gates.map((g) => [g.id, g.title]));
  const { study, headline, top } = summary;
  const nGates = Object.keys(entries[0]?.gate_fail_rates ?? {}).length;
  const shifts = entries.map((e) => Math.abs(rankShift(e)));
  const threshold = Math.max(3, Math.round(quantile(shifts, 0.75) ?? 5));
  const verdicts = pooledVerdicts(entries);
  const fall = top.largest_fall;
  const rise = top.largest_rise;

  return (
    <>
      <header className="wrap hero">
        <span className="kicker">
          A study of {formatInteger(study.n_patches)} patches written by AI agents
        </span>
        <h1 className="hero__title">Resolved is not mergeable.</h1>
        <p className="lede">
          SWE-bench Verified counts a task as solved when the hidden tests pass. We took the{' '}
          {formatInteger(study.n_patches)} patches that {study.n_submissions} public submissions
          wrote for its {study.n_instances} tasks and compared each one with the change the
          maintainers actually merged, using {numberWord(nGates)} deterministic merge gates.
        </p>
      </header>

      <section className="wrap" aria-label="Headline numbers">
        <div className="stats">
          <StatFigure
            value={formatPercent(headline.resolved_rate.value)}
            label="of patches pass the hidden tests"
            detail={`% resolved, pooled · 95% CI ${formatCI(headline.resolved_rate.ci)}`}
          />
          <StatFigure
            accent
            value={formatPercent(headline.mrr.value)}
            label="are resolved and ready to merge as written"
            detail={`Merge-Ready Rate · 95% CI ${formatCI(headline.mrr.ci)}`}
          />
          <StatFigure
            value={formatPercent(headline.ready_given_resolved.value)}
            label="of resolved patches clear every gate"
            detail={`P(ready | resolved) · 95% CI ${formatCI(headline.ready_given_resolved.ci)}`}
          />
          <StatFigure
            value={formatPercent(headline.gold_ready_rate.value)}
            label="of the maintainers’ own patches clear the same gates"
            detail={`Gold calibration · 95% CI ${formatCI(headline.gold_ready_rate.ci)}`}
          />
        </div>
      </section>

      <section className="wrap section verdicts" aria-labelledby="verdicts-h">
        <div className="section-head">
          <span className="kicker">After the tests pass</span>
          <h2 id="verdicts-h">What a maintainer would see in a resolved patch</h2>
          <p>
            Every resolved patch gets one verdict. <em>Ready</em>: all {nGates} gates pass.{' '}
            <em>Review</em>: a soft gate warns, for example the patch edits files the maintainers
            did not touch. <em>Block</em>: a hard gate fails, for example a reproduction script is
            left in the repository.
          </p>
        </div>
        <VerdictBar shares={verdicts} />
      </section>

      <section className="wrap section" aria-labelledby="slope-h">
        <div className="section-head">
          <span className="kicker">Two leaderboards</span>
          <h2 id="slope-h">The order changes when you ask for mergeable patches</h2>
          <p>
            On the left, the {entries.length} submissions ranked by % resolved, as on the public
            leaderboard. On the right, the same submissions ranked by Merge-Ready Rate. The two
            rankings agree only in part: Kendall’s τ is{' '}
            <strong className="num">{formatValue(headline.kendall_tau.value, 'tau')}</strong> (95%
            CI {formatCI(headline.kendall_tau.ci, 'tau')}), and {headline.n_rank_changes} of{' '}
            {entries.length} submissions change place. {fall.name}, ranked {fall.rank_resolved} on
            tests, is {ordinal(fall.rank_mrr)} on merge-readiness; {rise.name} goes{' '}
            {describeShift(rankShift(rise))}.
          </p>
        </div>
        <SlopeChart entries={entries} threshold={threshold} />
        <details className="fallback">
          <summary>Show the two rankings as a table</summary>
          <div className="scroll-x">
            <table className="datatable">
              <caption className="visually-hidden">
                Rank by % resolved and by Merge-Ready Rate for each submission
              </caption>
              <thead>
                <tr>
                  <th scope="col">Submission</th>
                  <th scope="col" className="r">
                    Resolved
                  </th>
                  <th scope="col" className="r">
                    Rank
                  </th>
                  <th scope="col" className="r">
                    MRR
                  </th>
                  <th scope="col" className="r">
                    Rank
                  </th>
                  <th scope="col" className="r">
                    Shift
                  </th>
                </tr>
              </thead>
              <tbody>
                {[...entries]
                  .sort((a, b) => a.rank_resolved - b.rank_resolved || a.name.localeCompare(b.name))
                  .map((e) => (
                    <tr key={e.id}>
                      <th scope="row">{e.name}</th>
                      <td className="r num">{formatPercent(e.resolved)}</td>
                      <td className="r num">{e.rank_resolved}</td>
                      <td className="r num">{formatPercent(e.mrr)}</td>
                      <td className="r num">{e.rank_mrr}</td>
                      <td className="r">{describeShift(rankShift(e))}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </details>
      </section>

      <section className="wrap section" aria-labelledby="findings-h">
        <div className="section-head">
          <span className="kicker">Findings</span>
          <h2 id="findings-h">What the audit shows</h2>
        </div>
        <ol className="findings">
          {summary.findings.map((f, i) => (
            <li key={f.id} className="finding">
              <span className="finding__n num" aria-hidden="true">
                {String(i + 1).padStart(2, '0')}
              </span>
              <p className="finding__head">
                <Template template={f.headline} values={f.values} context={{ gateTitles }} />
              </p>
              {f.detail && (
                <p className="finding__detail">
                  <Template template={f.detail} values={f.values} context={{ gateTitles }} />
                </p>
              )}
            </li>
          ))}
        </ol>
      </section>

      <section className="wrap section" aria-labelledby="next-h">
        <h2 id="next-h" className="visually-hidden">
          Read further
        </h2>
        <ul className="onward">
          <li>
            <Link to="/leaderboard">Leaderboard</Link>
            <span>Sort all {entries.length} submissions by either measure, with intervals.</span>
          </li>
          <li>
            <Link to="/gates">Gates</Link>
            <span>Which checks fail, for whom, and how often they fire on human patches.</span>
          </li>
          <li>
            <Link to="/explorer">Explorer</Link>
            <span>Read agent patches next to the merged fix, with every finding in place.</span>
          </li>
          <li>
            <Link to="/method">Method</Link>
            <span>
              How the tasks were rebuilt, how the gates were calibrated, and what could be wrong.
            </span>
          </li>
        </ul>
      </section>
    </>
  );
}
