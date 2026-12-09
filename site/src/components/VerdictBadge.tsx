import type { Verdict } from '../data/types';
import './VerdictBadge.css';

const LABEL: Record<Verdict, string> = { ready: 'Ready', review: 'Review', block: 'Block' };

/** Verdict as a word plus a shape (filled, half, outline square), never colour alone. */
export function VerdictBadge({
  verdict,
  score,
  small,
}: {
  verdict: Verdict;
  score?: number;
  small?: boolean;
}) {
  return (
    <span className={`vbadge vbadge--${verdict}${small ? ' vbadge--small' : ''}`}>
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true" className="vbadge__mark">
        {verdict === 'ready' && <circle cx="5" cy="5" r="4.5" />}
        {verdict === 'review' && (
          <>
            <circle cx="5" cy="5" r="4" fill="none" strokeWidth="1.2" />
            <path d="M5 1a4 4 0 0 1 0 8z" />
          </>
        )}
        {verdict === 'block' && <rect x="0.5" y="0.5" width="9" height="9" />}
      </svg>
      <span className="vbadge__label">{LABEL[verdict]}</span>
      {score !== undefined && (
        <span className="vbadge__score num" aria-label={`score ${score} out of 100`}>
          {score}
        </span>
      )}
    </span>
  );
}
