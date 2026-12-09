import type { CI, FindingValue, ValueFormat } from '../data/types';

const MINUS = '−';
const intFmt = new Intl.NumberFormat('en-US', { maximumFractionDigits: 0 });

/** Replace a leading hyphen-minus with a true minus sign for typographic numerals. */
function signed(text: string): string {
  return text.startsWith('-') ? `${MINUS}${text.slice(1)}` : text;
}

/**
 * Format a fraction as a percentage. Values below 10 % keep one decimal so small rates
 * (2.4 % vs 2.0 %) stay distinguishable; larger values are whole numbers.
 */
export function formatPercent(
  fraction: number,
  opts: { digits?: number; sign?: boolean } = {},
): string {
  if (!Number.isFinite(fraction)) return '–';
  const pct = fraction * 100;
  const digits = opts.digits ?? (Math.abs(pct) < 10 && pct !== 0 ? 1 : 0);
  let text = pct.toFixed(digits);
  // Automatic precision never shows a redundant ".0" ("5%", not "5.0%").
  if (opts.digits === undefined) text = text.replace(/\.0$/, '');
  if (/^-0(\.0+)?$/.test(text)) text = text.slice(1);
  const plus = opts.sign && pct > 0 ? '+' : '';
  return `${plus}${signed(text)}%`;
}

/** Percentage digits only (no % sign), for dense tables where the header carries the unit. */
export function formatPercentNumber(fraction: number, digits = 1): string {
  if (!Number.isFinite(fraction)) return '–';
  return signed((fraction * 100).toFixed(digits));
}

export function formatInteger(value: number): string {
  if (!Number.isFinite(value)) return '–';
  return signed(intFmt.format(Math.round(value)));
}

/** Plain number with at most `digits` decimals, trailing zeros trimmed. */
export function formatNumber(value: number, digits = 2): string {
  if (!Number.isFinite(value)) return '–';
  const fixed = value.toFixed(digits);
  const trimmed = fixed.includes('.') ? fixed.replace(/0+$/, '').replace(/\.$/, '') : fixed;
  return signed(trimmed === '-0' ? '0' : trimmed);
}

export function formatValue(value: number, format: ValueFormat): string {
  switch (format) {
    case 'percent':
      return formatPercent(value);
    case 'pp': {
      const pts = Math.round(value * 100);
      return `${signed(String(pts))} point${Math.abs(pts) === 1 ? '' : 's'}`;
    }
    case 'integer':
      return formatInteger(value);
    case 'number':
      return formatNumber(value, 2);
    case 'ratio':
      return `${formatNumber(value, 1)}×`;
    case 'tau':
      return formatNumber(value, 2).replace(/^(-?)0?\./, '$10.');
    case 'text':
      return String(value);
  }
}

/** Context for rendering finding values that name things. */
export interface TemplateContext {
  /** Gate id to display title, from gates.json. */
  gateTitles?: Readonly<Record<string, string>>;
}

/**
 * Format one finding value. `text` values (and any string value) are shown verbatim, except
 * that a known gate id is replaced by the gate's title.
 */
export function formatFindingValue(v: FindingValue, ctx: TemplateContext = {}): string {
  if (v.format === 'text' || typeof v.value === 'string') {
    const text = String(v.value);
    return ctx.gateTitles?.[text] ?? text;
  }
  return formatValue(v.value, v.format);
}

/** "38–44%" for percentages, "0.58–0.71" otherwise. */
export function formatCI(ci: CI, format: ValueFormat = 'percent'): string {
  const [lo, hi] = ci;
  if (format === 'percent') {
    const digits = Math.abs(hi * 100) < 10 ? 1 : 0;
    return `${formatPercentNumber(lo, digits)}–${formatPercent(hi, { digits })}`;
  }
  return `${formatValue(lo, format)}–${formatValue(hi, format)}`;
}

/** Format a p-value the way a paper would: "p < 0.001" below the floor, otherwise two significant figures. */
export function formatP(p: number): string {
  if (!Number.isFinite(p)) return 'p = –';
  if (p < 0.001) return 'p < 0.001';
  return `p = ${Number(p.toPrecision(2))}`;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "2024-06-20" -> "Jun 2024" (or "20 Jun 2024" with `day`). Parsed as a calendar date, never local time. */
export function formatDate(iso: string, opts: { day?: boolean } = {}): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return iso;
  const [, y, mo, d] = m;
  const month = MONTHS[Number(mo) - 1] ?? mo;
  return opts.day ? `${Number(d)} ${month} ${y}` : `${month} ${y}`;
}

export function yearOf(iso: string): number {
  return Number(iso.slice(0, 4));
}

/* ------------------------------------------------------------------ templates */

export type TemplatePart =
  | { kind: 'text'; text: string }
  | { kind: 'value'; name: string; text: string; value: FindingValue };

/**
 * Split a finding template ("Only {rgr} of …") into text and formatted value parts.
 * Unknown placeholders are left verbatim so a data error is visible rather than silent.
 */
export function renderTemplate(
  template: string,
  values: Record<string, FindingValue>,
  ctx: TemplateContext = {},
): TemplatePart[] {
  const parts: TemplatePart[] = [];
  const re = /\{(\w+)\}/g;
  let last = 0;
  for (let m = re.exec(template); m; m = re.exec(template)) {
    const name = m[1] ?? '';
    const value = values[name];
    if (m.index > last) parts.push({ kind: 'text', text: template.slice(last, m.index) });
    if (value) parts.push({ kind: 'value', name, text: formatFindingValue(value, ctx), value });
    else parts.push({ kind: 'text', text: m[0] });
    last = m.index + m[0].length;
  }
  if (last < template.length) parts.push({ kind: 'text', text: template.slice(last) });
  return parts;
}

export function templateToString(
  template: string,
  values: Record<string, FindingValue>,
  ctx: TemplateContext = {},
): string {
  return renderTemplate(template, values, ctx)
    .map((p) => p.text)
    .join('');
}
