import { linkHorizontal } from 'd3-shape';
import { useId, useMemo, useState, type KeyboardEvent } from 'react';

import type { LeaderboardEntry } from '../data/types';
import { formatPercent, formatPercentNumber } from '../lib/format';
import { describeShift, rankShift } from '../lib/rank';
import { fitText, useWidth } from '../lib/useWidth';
import './SlopeChart.css';

interface Props {
  entries: LeaderboardEntry[];
  /** |shift| at or above which a line is coloured. */
  threshold: number;
}

type Mover = 'up' | 'down' | 'flat';

interface Row {
  e: LeaderboardEntry;
  left: number;
  right: number;
  shift: number;
  mover: Mover;
}

const link = linkHorizontal<
  { source: [number, number]; target: [number, number] },
  [number, number]
>()
  .source((d) => d.source)
  .target((d) => d.target);

/** Slot order for a ranking: rank first, then name, so tied ranks get distinct rows. */
function slots(entries: LeaderboardEntry[], rank: (e: LeaderboardEntry) => number) {
  const order = [...entries].sort((a, b) => rank(a) - rank(b) || a.name.localeCompare(b.name));
  return new Map(order.map((e, i) => [e.id, i]));
}

function rankLabel(rank: number, tied: boolean) {
  return tied ? `=${rank}` : String(rank);
}

export function SlopeChart({ entries, threshold }: Props) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [active, setActive] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(null);
  const titleId = useId();
  const descId = useId();

  const narrow = width < 640;
  const rowH = narrow ? 16 : 19;
  const top = 44;
  const height = top + entries.length * rowH + 8;
  const labelW = narrow ? 58 : Math.min(300, Math.max(220, width * 0.27));
  const x0 = labelW;
  const x1 = width - labelW;

  const rows: Row[] = useMemo(() => {
    const L = slots(entries, (e) => e.rank_resolved);
    const R = slots(entries, (e) => e.rank_mrr);
    return entries.map((e) => {
      const shift = rankShift(e);
      const mover: Mover = shift >= threshold ? 'up' : shift <= -threshold ? 'down' : 'flat';
      return { e, left: L.get(e.id) ?? 0, right: R.get(e.id) ?? 0, shift, mover };
    });
  }, [entries, threshold]);

  const tiesResolved = useMemo(() => countBy(entries.map((e) => e.rank_resolved)), [entries]);
  const tiesMrr = useMemo(() => countBy(entries.map((e) => e.rank_mrr)), [entries]);
  const y = (slot: number) => top + slot * rowH + rowH / 2;

  const focusId = active ?? pinned;
  const focusRow = rows.find((r) => r.e.id === focusId) ?? null;
  // Draw coloured and active lines last so they sit on top.
  const drawOrder = [...rows].sort(
    (a, b) =>
      Number(a.e.id === focusId) - Number(b.e.id === focusId) ||
      Number(a.mover !== 'flat') - Number(b.mover !== 'flat'),
  );

  const byLeft = [...rows].sort((a, b) => a.left - b.left);
  const step = (dir: 1 | -1) => {
    const idx = byLeft.findIndex((r) => r.e.id === focusId);
    const next = byLeft[Math.min(byLeft.length - 1, Math.max(0, idx + dir))] ?? byLeft[0];
    if (next) {
      setPinned(next.e.id);
      setActive(null);
    }
  };
  const onKeyDown = (ev: KeyboardEvent) => {
    if (ev.key === 'ArrowDown' || ev.key === 'j') {
      ev.preventDefault();
      step(1);
    } else if (ev.key === 'ArrowUp' || ev.key === 'k') {
      ev.preventDefault();
      step(-1);
    } else if (ev.key === 'Home') {
      ev.preventDefault();
      setPinned(byLeft[0]?.e.id ?? null);
    } else if (ev.key === 'End') {
      ev.preventDefault();
      setPinned(byLeft[byLeft.length - 1]?.e.id ?? null);
    }
  };

  const nameRoom = labelW - 34 - 44;

  return (
    <figure className="slope">
      <div className="slope__key" aria-hidden="true">
        <span className="slope__key-item slope__key-item--up">climbs {threshold}+ places</span>
        <span className="slope__key-item slope__key-item--down">falls {threshold}+ places</span>
        <span className="slope__key-item slope__key-item--flat">moves less</span>
      </div>

      <p className="slope__caption" aria-live="polite">
        {focusRow ? (
          <>
            <strong>{focusRow.e.name}</strong>{' '}
            <span className="muted">
              {formatPercent(focusRow.e.resolved)} resolved, rank {focusRow.e.rank_resolved} →{' '}
              {formatPercent(focusRow.e.mrr)} merge-ready, rank {focusRow.e.rank_mrr} (
              {describeShift(focusRow.shift)})
            </span>
          </>
        ) : (
          <span className="muted">Hover or tab to a line to follow one submission.</span>
        )}
      </p>

      <div
        ref={ref}
        className="slope__frame"
        tabIndex={0}
        role="group"
        aria-roledescription="slope chart"
        aria-labelledby={titleId}
        aria-describedby={descId}
        onKeyDown={onKeyDown}
        onMouseLeave={() => setActive(null)}
      >
        <svg width={width} height={height} className={focusId ? 'has-focus' : undefined}>
          <title id={titleId}>Rank by % resolved against rank by Merge-Ready Rate</title>
          <desc id={descId}>
            Each line joins a submission&apos;s rank when sorted by the share of tasks it resolves
            (left) to its rank when sorted by the share it resolves with a merge-ready patch
            (right). Use the up and down arrow keys to step through submissions. A table with the
            same data follows the chart.
          </desc>

          <text className="slope__head" x={0} y={14}>
            By % resolved
          </text>
          <text className="slope__head" x={width} y={14} textAnchor="end">
            By Merge-Ready Rate
          </text>
          {!narrow && (
            <>
              <text className="slope__sub" x={0} y={30}>
                rank · submission
              </text>
              <text className="slope__sub" x={x0 - 8} y={30} textAnchor="end">
                resolved
              </text>
              <text className="slope__sub" x={x1 + 8} y={30}>
                MRR
              </text>
              <text className="slope__sub" x={width} y={30} textAnchor="end">
                submission · rank
              </text>
            </>
          )}

          <g className="slope__lines">
            {drawOrder.map((r) => {
              const isFocus = r.e.id === focusId;
              return (
                <g
                  key={r.e.id}
                  className={`slope__row slope__row--${r.mover}${isFocus ? ' is-focus' : ''}`}
                  onMouseEnter={() => setActive(r.e.id)}
                  onClick={() => setPinned(r.e.id)}
                >
                  <path
                    className="slope__hit"
                    d={link({ source: [x0, y(r.left)], target: [x1, y(r.right)] }) ?? undefined}
                  />
                  <path
                    className="slope__line"
                    d={link({ source: [x0, y(r.left)], target: [x1, y(r.right)] }) ?? undefined}
                  />
                  <circle className="slope__dot" cx={x0} cy={y(r.left)} r={2.5} />
                  <circle className="slope__dot" cx={x1} cy={y(r.right)} r={2.5} />
                </g>
              );
            })}
          </g>

          <g className="slope__labels">
            {rows.map((r) => {
              const isFocus = r.e.id === focusId;
              const cls = `slope__label slope__label--${r.mover}${isFocus ? ' is-focus' : ''}`;
              const tL = (tiesResolved.get(r.e.rank_resolved) ?? 0) > 1;
              const tR = (tiesMrr.get(r.e.rank_mrr) ?? 0) > 1;
              return (
                <g key={r.e.id} className={cls} onMouseEnter={() => setActive(r.e.id)}>
                  <text x={0} y={y(r.left)} dy="0.35em" className="slope__rank">
                    {rankLabel(r.e.rank_resolved, tL)}
                  </text>
                  {!narrow && (
                    <text x={34} y={y(r.left)} dy="0.35em" className="slope__name">
                      {fitText(r.e.name, nameRoom)}
                      <title>{r.e.name}</title>
                    </text>
                  )}
                  <text
                    x={x0 - 8}
                    y={y(r.left)}
                    dy="0.35em"
                    textAnchor="end"
                    className="slope__val"
                  >
                    {formatPercentNumber(r.e.resolved, 0)}
                  </text>

                  <text x={x1 + 8} y={y(r.right)} dy="0.35em" className="slope__val">
                    {formatPercentNumber(r.e.mrr, 0)}
                  </text>
                  {!narrow && (
                    <text x={x1 + 44} y={y(r.right)} dy="0.35em" className="slope__name">
                      {fitText(r.e.name, nameRoom)}
                      <title>{r.e.name}</title>
                    </text>
                  )}
                  <text
                    x={width}
                    y={y(r.right)}
                    dy="0.35em"
                    textAnchor="end"
                    className="slope__rank"
                  >
                    {rankLabel(r.e.rank_mrr, tR)}
                  </text>
                </g>
              );
            })}
          </g>
        </svg>
      </div>
      <figcaption className="note slope__note">
        Values are percentages of all {entries[0]?.n_instances ?? ''} tasks. Tied ranks are marked
        “=”. {narrow ? 'Tap a line to name it.' : 'Click a line to keep it highlighted.'}
      </figcaption>
    </figure>
  );
}

function countBy(xs: number[]) {
  const m = new Map<number, number>();
  for (const x of xs) m.set(x, (m.get(x) ?? 0) + 1);
  return m;
}
