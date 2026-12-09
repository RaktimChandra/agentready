import { describe, expect, it } from 'vitest';

import { contrast, mixOklab, parseHex, readableInk, toHex } from './color';

describe('colour utilities', () => {
  it('round-trips hex', () => {
    expect(toHex(parseHex('#08709c'))).toBe('#08709c');
    expect(parseHex('#fff')).toEqual([255, 255, 255]);
  });

  it('computes WCAG contrast', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 1);
    expect(contrast('#777777', '#777777')).toBeCloseTo(1, 5);
  });

  it('mixes in OKLab with exact end points', () => {
    expect(mixOklab('#f3efe6', '#1f1b16', 0)).toBe('#f3efe6');
    expect(mixOklab('#f3efe6', '#1f1b16', 1)).toBe('#1f1b16');
  });

  it('always finds AA-readable text along a grey ramp', () => {
    for (let t = 0; t <= 1.0001; t += 0.02) {
      const bg = mixOklab('#f3efe6', '#1f1b16', t);
      expect(contrast(bg, readableInk(bg, '#1a1915', '#fbf9f4'))).toBeGreaterThanOrEqual(4.5);
    }
  });
});
