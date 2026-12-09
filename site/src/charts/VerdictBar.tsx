import type { Verdict } from '../data/types';
import { formatPercent } from '../lib/format';
import './VerdictBar.css';

const ORDER: { key: Verdict; label: string; note: string }[] = [
  { key: 'ready', label: 'Ready', note: 'merge as written' },
  { key: 'review', label: 'Review', note: 'a soft gate warns' },
  { key: 'block', label: 'Block', note: 'a hard gate fails' },
];

/** One 100 % bar of verdict shares, labelled in place; segments are separated by a paper gap. */
export function VerdictBar({
  shares,
  compact = false,
}: {
  shares: Record<Verdict, number>;
  compact?: boolean;
}) {
  const label = ORDER.map((o) => `${o.label} ${formatPercent(shares[o.key])}`).join(', ');
  return (
    <div className={`vbar${compact ? ' vbar--compact' : ''}`}>
      <div
        className="vbar__track"
        role="img"
        aria-label={`Verdicts among resolved patches: ${label}`}
      >
        {ORDER.map((o) => (
          <div
            key={o.key}
            className={`vbar__seg vbar__seg--${o.key}`}
            style={{ flexGrow: Math.max(shares[o.key], 0.0001) }}
          />
        ))}
      </div>
      {!compact && (
        <div className="vbar__labels" aria-hidden="true">
          {ORDER.map((o) => (
            <div
              key={o.key}
              className={`vbar__label vbar__label--${o.key}`}
              style={{ flexGrow: Math.max(shares[o.key], 0.18) }}
            >
              <span className="vbar__pct num">{formatPercent(shares[o.key])}</span>
              <span className="vbar__name">{o.label}</span>
              <span className="vbar__note">{o.note}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
