import { useMemo, useState } from 'react';

import type { GateInfo, LeaderboardEntry } from '../data/types';
import { formatInteger, formatPercent, formatPercentNumber } from '../lib/format';
import { fitText } from '../lib/useWidth';
import './Heatmap.css';

export type ColumnOrder = 'mrr' | 'resolved' | 'date';

interface Props {
  gates: GateInfo[];
  entries: LeaderboardEntry[];
  order: ColumnOrder;
  /** Gold failure rate above which a gate is flagged. */
  goldThreshold: number;
}

interface Hover {
  gate: string;
  col: string;
}

/** Upper end of the colour scale: the 98th percentile of cell values, rounded up to 5 %. */
function scaleMax(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const p = sorted[Math.floor(0.98 * (sorted.length - 1))] ?? 0.1;
  return Math.max(0.1, Math.ceil(p * 20) / 20);
}

/** Share of the dark end mixed into the light end, 0–100. Square root spreads the low end. */
function heatMix(rate: number, max: number): number {
  const t = Math.min(1, Math.max(0, rate / max));
  return Math.round(Math.sqrt(t) * 100);
}

export function Heatmap({ gates, entries, order, goldThreshold }: Props) {
  const [hover, setHover] = useState<Hover | null>(null);

  const columns = useMemo(() => {
    const cols = [...entries];
    if (order === 'mrr')
      cols.sort((a, b) => a.rank_mrr - b.rank_mrr || a.name.localeCompare(b.name));
    if (order === 'resolved')
      cols.sort((a, b) => a.rank_resolved - b.rank_resolved || a.name.localeCompare(b.name));
    if (order === 'date')
      cols.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name));
    return cols;
  }, [entries, order]);

  const max = useMemo(
    () => scaleMax(entries.flatMap((e) => gates.map((g) => e.gate_fail_rates[g.id] ?? 0))),
    [entries, gates],
  );

  const cellStyle = (rate: number) => {
    const mix = heatMix(rate, max);
    return {
      background: `color-mix(in oklab, var(--heat-1) ${mix}%, var(--heat-0))`,
      color: mix > 60 ? 'var(--paper)' : 'var(--ink)',
    };
  };

  const hoverGate = gates.find((g) => g.id === hover?.gate);
  const hoverEntry = columns.find((e) => e.id === hover?.col);

  return (
    <div className="heat">
      <div className="heat__top">
        <div className="heat__legend" aria-hidden="true">
          <span className="heat__legend-label">
            Share of resolved patches on which the gate fires
          </span>
          <div className="heat__ramp" />
          <div className="heat__ticks num">
            <span>0%</span>
            <span>{formatPercent(max / 4)}</span>
            <span>{formatPercent(max)}+</span>
          </div>
        </div>
        <p className="heat__readout" aria-live="polite">
          {hoverGate && hover?.col === 'gold' ? (
            <>
              <strong>{hoverGate.id}</strong> fires on{' '}
              <strong className="num">{formatPercent(hoverGate.gold_fail_rate)}</strong> of{' '}
              {formatInteger(hoverGate.gold_n)} gold patches
              {hoverGate.gold_fail_rate > goldThreshold ? ', above the calibration budget.' : '.'}
            </>
          ) : hoverGate && hoverEntry ? (
            <>
              <strong>{hoverEntry.name}</strong>: {hoverGate.id} fires on{' '}
              <strong className="num">
                {formatPercent(hoverEntry.gate_fail_rates[hoverGate.id] ?? 0)}
              </strong>{' '}
              of its {formatInteger(hoverEntry.n_resolved)} resolved patches.
            </>
          ) : (
            <span className="muted">Point at a cell to read it in full.</span>
          )}
        </p>
      </div>

      <div className="heat-scroll" tabIndex={0} role="region" aria-labelledby="heat-cap">
        <table className="heat__table" onMouseLeave={() => setHover(null)}>
          <caption id="heat-cap" className="visually-hidden">
            Percentage of resolved patches on which each gate warns or fails, by submission. The
            first data column is the failure rate on the human-merged gold patches.
          </caption>
          <thead>
            <tr>
              <th scope="col" className="heat__corner">
                <span className="heat__corner-label">Gate</span>
              </th>
              <th scope="col" className="heat__colhead heat__colhead--gold">
                <span>Gold patches</span>
              </th>
              {columns.map((e) => (
                <th
                  key={e.id}
                  scope="col"
                  className={`heat__colhead${hover?.col === e.id ? ' is-hover' : ''}`}
                  title={e.name}
                >
                  <span>{fitText(e.name, 150, 6)}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {gates.map((g) => {
              const flagged = g.gold_fail_rate > goldThreshold;
              return (
                <tr key={g.id} className={hover?.gate === g.id ? 'is-hover' : undefined}>
                  <th scope="row" className="heat__rowhead">
                    <span className="heat__gid">{g.id}</span>
                    <span className="heat__gtitle">
                      {g.title} · {g.kind}
                    </span>
                  </th>
                  <td
                    className={`heat__cell heat__cell--gold${flagged ? ' is-flagged' : ''}`}
                    style={cellStyle(g.gold_fail_rate)}
                    onMouseEnter={() => setHover({ gate: g.id, col: 'gold' })}
                  >
                    {formatPercentNumber(g.gold_fail_rate, g.gold_fail_rate < 0.1 ? 1 : 0)}
                    {flagged && (
                      <>
                        <span aria-hidden="true" className="heat__flag" />
                        <span className="visually-hidden">
                          {' '}
                          (above the {formatPercent(goldThreshold)} budget)
                        </span>
                      </>
                    )}
                  </td>
                  {columns.map((e) => {
                    const rate = e.gate_fail_rates[g.id] ?? 0;
                    return (
                      <td
                        key={e.id}
                        className={`heat__cell${hover?.col === e.id ? ' is-col' : ''}`}
                        style={cellStyle(rate)}
                        onMouseEnter={() => setHover({ gate: g.id, col: e.id })}
                      >
                        {formatPercentNumber(rate, 0)}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="note heat__note">
        Numbers are percentages. Columns after the first are submissions,{' '}
        {order === 'mrr'
          ? 'best Merge-Ready Rate on the left'
          : order === 'resolved'
            ? 'best % resolved on the left'
            : 'oldest on the left'}
        . A corner mark in the gold column flags a gate that fires on more than{' '}
        {formatPercent(goldThreshold)} of the patches maintainers merged.
      </p>
    </div>
  );
}
