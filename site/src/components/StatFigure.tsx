interface Props {
  value: string;
  label: string;
  detail?: string;
  accent?: boolean;
}

/** A headline number set large, with its meaning in words directly under it. */
export function StatFigure({ value, label, detail, accent }: Props) {
  return (
    <div className={`stat${accent ? ' stat--accent' : ''}`}>
      <p className="stat__value num">{value}</p>
      <p className="stat__label">{label}</p>
      {detail && <p className="stat__detail">{detail}</p>}
    </div>
  );
}
