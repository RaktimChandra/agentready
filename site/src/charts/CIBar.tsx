import type { CI } from '../data/types';

interface Props {
  /** Merge-Ready Rate and its interval, as fractions. */
  value: number;
  ci: CI;
  /** % resolved, drawn as a pale bar behind so the gap is visible. */
  context?: number;
  /** Upper end of the shared scale (fraction). */
  max: number;
  width?: number;
}

/** Inline interval chart for a table cell: pale context bar, accent bar, ink CI whisker. */
export function CIBar({ value, ci, context, max, width = 132 }: Props) {
  const h = 14;
  const x = (v: number) => Math.max(0, Math.min(width, (v / max) * width));
  return (
    <svg className="cibar" width={width} height={h} aria-hidden="true" focusable="false">
      {context !== undefined && (
        <rect className="cibar__context" x={0} y={3} width={x(context)} height={8} />
      )}
      <rect className="cibar__value" x={0} y={3} width={x(value)} height={8} />
      <line className="cibar__ci" x1={x(ci[0])} x2={x(ci[1])} y1={7} y2={7} />
      <line className="cibar__ci" x1={x(ci[0])} x2={x(ci[0])} y1={3.5} y2={10.5} />
      <line className="cibar__ci" x1={x(ci[1])} x2={x(ci[1])} y1={3.5} y2={10.5} />
    </svg>
  );
}
