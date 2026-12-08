import { useSummary } from '../data/load';

/** Shown only when summary.json declares itself synthetic. */
export function PreviewRibbon() {
  const summary = useSummary();
  if (summary.status !== 'ready' || !summary.data.synthetic) return null;
  return (
    <div className="ribbon" role="note">
      <div className="wrap ribbon__inner">
        <span className="ribbon__tag">Preview data</span>
        <span className="ribbon__text">
          Every number and patch on this site is synthetic until the study export replaces the
          fixtures. Submission names are invented.
        </span>
      </div>
    </div>
  );
}
