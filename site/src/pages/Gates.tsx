import { useState } from 'react';

import { Heatmap, type ColumnOrder } from '../charts/Heatmap';
import { RepoDots } from '../charts/RepoDots';
import { ResourceStatus } from '../components/Status';
import { all, useGates, useLeaderboard, useRepos, useSummary } from '../data/load';
import type { GateInfo } from '../data/types';
import { formatCI, formatPercent } from '../lib/format';
import { numberWord } from '../lib/words';
import './Gates.css';

const ORDERS: { key: ColumnOrder; label: string }[] = [
  { key: 'mrr', label: 'Merge-Ready rank' },
  { key: 'resolved', label: '% resolved rank' },
  { key: 'date', label: 'Release date' },
];

export default function Gates() {
  const res = all(useSummary(), useLeaderboard(), useGates(), useRepos());
  const [order, setOrder] = useState<ColumnOrder>('mrr');
  if (res.status !== 'ready') {
    return (
      <div className="wrap">
        <ResourceStatus resource={res} label="gate data" />
      </div>
    );
  }
  const [summary, board, gatesFile, reposFile] = res.data;
  const gates = gatesFile.gates;
  const threshold = summary.study.gold_threshold;
  const hard = gates.filter((g) => g.kind === 'hard');
  const soft = gates.filter((g) => g.kind === 'soft');
  const flagged = gates.filter((g) => g.gold_fail_rate > threshold);
  const commonest = [...gates].sort((a, b) => b.agent_fail_rate - a.agent_fail_rate)[0];
  const barMax = Math.max(
    ...gates.map((g) => Math.max(g.agent_fail_rate, g.gold_fail_ci[1])),
    0.05,
  );

  return (
    <>
      <header className="wrap page-head">
        <span className="kicker">Gates</span>
        <h1>{capitalise(numberWord(gates.length))} checks a reviewer would make</h1>
        <p className="lede">
          Each gate is a deterministic test of one thing a maintainer looks for.{' '}
          {capitalise(numberWord(hard.length))} are hard gates: failing one blocks the patch.{' '}
          {capitalise(numberWord(soft.length))} are soft: they send it to review. Every gate was
          first run on the patches maintainers merged, to see how often it fires on work that was
          accepted.
        </p>
      </header>

      <section className="wrap" aria-labelledby="heat-h">
        <div className="section-head">
          <h2 id="heat-h">Where resolved patches fall short</h2>
          <p>
            The darker the cell, the more often the gate fires on that submission’s resolved
            patches.
            {commonest && (
              <>
                {' '}
                The most common problem overall is <strong>
                  {commonest.title.toLowerCase()}
                </strong>{' '}
                ({commonest.id}), on{' '}
                <strong className="num">{formatPercent(commonest.agent_fail_rate)}</strong> of
                resolved patches.
              </>
            )}{' '}
            The first column runs the same gates on the gold patches.
          </p>
        </div>
        <div className="heat-controls">
          <span className="control-label" id="order-l">
            Order submissions by
          </span>
          <div className="seg" role="group" aria-labelledby="order-l">
            {ORDERS.map((o) => (
              <button
                key={o.key}
                type="button"
                aria-pressed={order === o.key}
                onClick={() => setOrder(o.key)}
              >
                {o.label}
              </button>
            ))}
          </div>
        </div>
        <Heatmap
          gates={gates}
          entries={board.submissions}
          order={order}
          goldThreshold={threshold}
        />
      </section>

      <section className="wrap section" aria-labelledby="cat-h">
        <div className="section-head">
          <span className="kicker">The catalogue</span>
          <h2 id="cat-h">What each gate checks</h2>
          <p>
            Bars compare how often a gate fires on resolved agent patches with how often it fires on
            gold patches, on one scale. A gate that fires on more than {formatPercent(threshold)} of
            gold patches is a noisy gate:{' '}
            {flagged.length === 0 ? 'none do' : `${numberWord(flagged.length)} do`}, and their
            thresholds were left as designed rather than tuned on agent results.
          </p>
        </div>
        <div className="catalogue">
          {gates.map((g) => (
            <GateCard key={g.id} gate={g} max={barMax} threshold={threshold} />
          ))}
        </div>
      </section>

      <section className="wrap section" aria-labelledby="repo-h">
        <div className="section-head">
          <span className="kicker">By repository</span>
          <h2 id="repo-h">Some codebases are harder to change cleanly</h2>
          <p>
            Readiness of resolved patches varies by project. Where the gold ring sits far to the
            right of the dot, agents fall short of the standard that project’s maintainers meet;
            where the two are close, the gates are hard on everyone.
          </p>
        </div>
        <RepoDots repos={reposFile.repos} />
      </section>
    </>
  );
}

function GateCard({ gate, max, threshold }: { gate: GateInfo; max: number; threshold: number }) {
  const w = (v: number) => `${Math.min(100, (v / max) * 100)}%`;
  const flagged = gate.gold_fail_rate > threshold;
  return (
    <article className={`gate${flagged ? ' gate--flagged' : ''}`} aria-labelledby={`g-${gate.id}`}>
      <header className="gate__head">
        <code className="gate__id">{gate.id}</code>
        <span className={`gate__kind gate__kind--${gate.kind}`}>
          {gate.kind === 'hard' ? 'Hard · blocks' : 'Soft · review'}
        </span>
      </header>
      <h3 id={`g-${gate.id}`} className="gate__title">
        {gate.title}
      </h3>
      <p className="gate__summary">{gate.summary}</p>
      <dl className="gate__dl">
        <dt>Fails when</dt>
        <dd>{gate.fails_when}</dd>
        <dt>Why it matters</dt>
        <dd>{gate.rationale}</dd>
      </dl>
      <div className="gate__bars">
        <div className="gate__bar">
          <span className="gate__bar-label">Agents</span>
          <span className="gate__track">
            <span
              className="gate__fill gate__fill--agent"
              style={{ width: w(gate.agent_fail_rate) }}
            />
          </span>
          <span className="gate__bar-val num">{formatPercent(gate.agent_fail_rate)}</span>
        </div>
        <div className="gate__bar">
          <span className="gate__bar-label">Gold</span>
          <span className="gate__track">
            <span
              className="gate__fill gate__fill--gold"
              style={{ width: w(gate.gold_fail_rate) }}
            />
            <span
              className="gate__ci"
              style={{
                left: w(gate.gold_fail_ci[0]),
                width: `calc(${w(gate.gold_fail_ci[1])} - ${w(gate.gold_fail_ci[0])})`,
              }}
            />
            <span
              className="gate__threshold"
              style={{ left: w(threshold) }}
              title={`${formatPercent(threshold)} budget`}
            />
          </span>
          <span className="gate__bar-val num" title={`95% CI ${formatCI(gate.gold_fail_ci)}`}>
            {formatPercent(gate.gold_fail_rate)}
          </span>
        </div>
      </div>
      {flagged && (
        <p className="gate__flag">
          Fires on more than {formatPercent(threshold)} of gold patches. Read its results with care.
        </p>
      )}
    </article>
  );
}

function capitalise(s: string) {
  return s.charAt(0).toUpperCase() + s.slice(1);
}
