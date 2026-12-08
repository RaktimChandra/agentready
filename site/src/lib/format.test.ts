import { describe, expect, it } from 'vitest';

import {
  formatCI,
  formatDate,
  formatInteger,
  formatNumber,
  formatP,
  formatPercent,
  formatValue,
  renderTemplate,
  templateToString,
} from './format';

describe('formatPercent', () => {
  it('rounds large rates to whole percentages', () => {
    expect(formatPercent(0.4123)).toBe('41%');
    expect(formatPercent(1)).toBe('100%');
  });

  it('keeps one decimal below 10 %', () => {
    expect(formatPercent(0.024)).toBe('2.4%');
    expect(formatPercent(0)).toBe('0%');
    expect(formatPercent(0.05)).toBe('5%');
    expect(formatPercent(0.05, { digits: 1 })).toBe('5.0%');
  });

  it('uses a true minus sign and optional plus', () => {
    expect(formatPercent(-0.12)).toBe('−12%');
    expect(formatPercent(0.12, { sign: true })).toBe('+12%');
  });

  it('does not print negative zero', () => {
    expect(formatPercent(-0.0001, { digits: 0 })).toBe('0%');
  });

  it('renders non-finite input as a dash', () => {
    expect(formatPercent(Number.NaN)).toBe('–');
  });
});

describe('formatValue', () => {
  it('formats each value kind', () => {
    expect(formatValue(15020, 'integer')).toBe('15,020');
    expect(formatValue(0.66, 'number')).toBe('0.66');
    expect(formatValue(1.7, 'number')).toBe('1.7');
    expect(formatValue(3.14, 'ratio')).toBe('3.1×');
    expect(formatValue(0.644, 'tau')).toBe('0.64');
    expect(formatValue(0.12, 'pp')).toBe('12 points');
    expect(formatValue(0.01, 'pp')).toBe('1 point');
  });

  it('trims trailing zeros from plain numbers', () => {
    expect(formatNumber(2.0)).toBe('2');
    expect(formatNumber(2.5)).toBe('2.5');
    expect(formatInteger(-3)).toBe('−3');
  });
});

describe('formatCI', () => {
  it('joins percentage bounds with an en dash and one unit', () => {
    expect(formatCI([0.388, 0.437])).toBe('39–44%');
    expect(formatCI([0.021, 0.034])).toBe('2.1–3.4%');
  });

  it('formats non-percentage intervals with the value format', () => {
    expect(formatCI([0.58, 0.71], 'tau')).toBe('0.58–0.71');
  });
});

describe('formatDate and formatP', () => {
  it('formats ISO dates without time-zone drift', () => {
    expect(formatDate('2024-06-01')).toBe('Jun 2024');
    expect(formatDate('2024-06-01', { day: true })).toBe('1 Jun 2024');
    expect(formatDate('not a date')).toBe('not a date');
  });

  it('floors tiny p-values', () => {
    expect(formatP(1e-12)).toBe('p < 0.001');
    expect(formatP(0.0098)).toBe('p = 0.0098');
  });
});

describe('renderTemplate', () => {
  const values = {
    rgr: { value: 0.3535, format: 'percent' as const },
    n: { value: 9100, format: 'integer' as const },
  };

  it('splits text and formatted values', () => {
    const parts = renderTemplate('Only {rgr} of {n} patches.', values);
    expect(parts.map((p) => p.kind)).toEqual(['text', 'value', 'text', 'value', 'text']);
    expect(templateToString('Only {rgr} of {n} patches.', values)).toBe(
      'Only 35% of 9,100 patches.',
    );
  });

  it('leaves unknown placeholders visible', () => {
    expect(templateToString('{missing} and {n}', values)).toBe('{missing} and 9,100');
  });

  it('handles templates with no placeholders', () => {
    expect(renderTemplate('Plain text.', values)).toEqual([{ kind: 'text', text: 'Plain text.' }]);
  });
});
