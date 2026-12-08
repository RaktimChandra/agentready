import { scaleLinear } from 'd3-scale';

import type { RepoEntry } from '../data/types';
import { formatCI, formatPercent } from '../lib/format';
import { useWidth } from '../lib/useWidth';
import './RepoDots.css';

/**
 * Dot plot, one row per repository: agents' P(ready | resolved) with its interval as a
 * filled dot and whisker, the gold patches' ready rate as an open ring on the same scale.
 */
export function RepoDots({ repos }: { repos: RepoEntry[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(720);
  const rows = [...repos].sort((a, b) => b.ready_given_resolved - a.ready_given_resolved);
  const narrow = width < 560;
  const labelW = narrow ? 118 : 190;
  const right = narrow ? 12 : 64;
  const rowH = 28;
  const top = 26;
  const height = top + rows.length * rowH + 4;
  const x = scaleLinear()
    .domain([0, 1])
    .range([labelW, Math.max(labelW + 60, width - right)]);
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <figure className="repodots">
      <div ref={ref}>
        <svg
          width={width}
          height={height}
          role="img"
          aria-label="Share of resolved agent patches that are ready, by repository, against the share of gold patches that are ready."
        >
          {ticks.map((t) => (
            <g key={t}>
              <line className="repodots__grid" x1={x(t)} x2={x(t)} y1={top - 6} y2={height} />
              <text className="repodots__tick" x={x(t)} y={12} textAnchor="middle">
                {formatPercent(t)}
              </text>
            </g>
          ))}
          {rows.map((r, i) => {
            const y = top + i * rowH + rowH / 2;
            const short = narrow ? (r.repo.split('/')[1] ?? r.repo) : r.repo;
            return (
              <g key={r.repo} className="repodots__row">
                <title>
                  {`${r.repo}: ${formatPercent(r.ready_given_resolved)} of resolved agent patches ready (95% CI ${formatCI(r.ready_given_resolved_ci)}); gold ${formatPercent(r.gold_ready_rate)}; ${r.n_instances} tasks`}
                </title>
                <line
                  className="repodots__rule"
                  x1={0}
                  x2={width}
                  y1={y + rowH / 2}
                  y2={y + rowH / 2}
                />
                <text className="repodots__label" x={0} y={y} dy="0.35em">
                  {short}
                  <tspan className="repodots__n" dx={6}>
                    {r.n_instances}
                  </tspan>
                </text>
                <line
                  className="repodots__link"
                  x1={x(r.ready_given_resolved)}
                  x2={x(r.gold_ready_rate)}
                  y1={y}
                  y2={y}
                />
                <line
                  className="repodots__ci"
                  x1={x(r.ready_given_resolved_ci[0])}
                  x2={x(r.ready_given_resolved_ci[1])}
                  y1={y}
                  y2={y}
                />
                <circle className="repodots__gold" cx={x(r.gold_ready_rate)} cy={y} r={5} />
                <circle className="repodots__agent" cx={x(r.ready_given_resolved)} cy={y} r={5} />
                {i === 0 && !narrow && (
                  <>
                    <text
                      className="repodots__ann"
                      x={x(r.ready_given_resolved)}
                      y={y - 9}
                      textAnchor="middle"
                    >
                      agents
                    </text>
                    <text
                      className="repodots__ann"
                      x={x(r.gold_ready_rate)}
                      y={y - 9}
                      textAnchor="middle"
                    >
                      gold
                    </text>
                  </>
                )}
                {!narrow && (
                  <text className="repodots__val" x={width} y={y} dy="0.35em" textAnchor="end">
                    {formatPercent(r.ready_given_resolved)}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
      <figcaption className="note">
        Filled dot: share of resolved agent patches that are ready, pooled over submissions, with
        its 95% interval. Open ring: share of the maintainers’ gold patches that are ready. The
        number after each name is the count of tasks from that repository.
      </figcaption>
    </figure>
  );
}
