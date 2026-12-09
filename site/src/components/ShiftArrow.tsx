import { describeShift } from '../lib/rank';

/** Rank movement as a drawn triangle plus a number, never colour alone. */
export function ShiftArrow({ shift }: { shift: number }) {
  const dir = shift > 0 ? 'up' : shift < 0 ? 'down' : 'flat';
  return (
    <span
      className={`shift shift--${dir}`}
      role="img"
      aria-label={describeShift(shift)}
      title={describeShift(shift)}
    >
      {dir === 'flat' ? (
        <span aria-hidden="true">–</span>
      ) : (
        <>
          <svg width="9" height="8" viewBox="0 0 9 8" aria-hidden="true">
            <path d={dir === 'up' ? 'M4.5 0 9 8H0z' : 'M4.5 8 0 0h9z'} fill="currentColor" />
          </svg>
          <span className="num" aria-hidden="true">
            {Math.abs(shift)}
          </span>
        </>
      )}
    </span>
  );
}
