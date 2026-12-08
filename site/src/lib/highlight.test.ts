import { describe, expect, it } from 'vitest';

import { highlightLine } from './highlight';

const types = (line: string) =>
  highlightLine(line)
    .tokens.filter((t) => t.text.trim() !== '')
    .map((t) => [t.type, t.text.trim()]);

describe('highlightLine', () => {
  it('marks keywords, definitions and builtins', () => {
    expect(types('def format_date(value, fmt=None):')).toEqual([
      ['keyword', 'def'],
      ['def', 'format_date'],
      ['plain', '(value, fmt='],
      ['keyword', 'None'],
      ['plain', '):'],
    ]);
    expect(types('    return len(text)')).toContainEqual(['builtin', 'len']);
  });

  it('does not treat attribute access as a builtin', () => {
    expect(types('obj.print(x)')).not.toContainEqual(['builtin', 'print']);
  });

  it('handles strings, prefixes and escapes', () => {
    expect(types(`x = r"\\*" + 'it\\'s'`)).toEqual([
      ['plain', 'x ='],
      ['string', 'r"\\*"'],
      ['plain', '+'],
      ['string', "'it\\'s'"],
    ]);
    expect(types('f"{name}!"')).toEqual([['string', 'f"{name}!"']]);
  });

  it('separates comments and numbers', () => {
    expect(types('n = 0x1F + 1e-9  # tolerance')).toEqual([
      ['plain', 'n ='],
      ['number', '0x1F'],
      ['plain', '+'],
      ['number', '1e-9'],
      ['comment', '# tolerance'],
    ]);
    // Digits inside identifiers are not numbers.
    expect(types('a1 = b2')).toEqual([['plain', 'a1 = b2']]);
  });

  it('carries an open triple-quoted string across lines', () => {
    const first = highlightLine('    """Start of a docstring');
    expect(first.state.openString).toBe('"""');
    const second = highlightLine('    still docstring""" + x', first.state);
    expect(second.tokens[0]).toEqual({ type: 'string', text: '    still docstring"""' });
    expect(second.state.openString).toBeNull();
    const oneLine = highlightLine('    """One line."""');
    expect(oneLine.state.openString).toBeNull();
  });

  it('recognises decorators only at the start of a line', () => {
    expect(types('@property')).toEqual([['decorator', '@property']]);
    expect(types('a @ b')).not.toContainEqual(['decorator', '@']);
  });

  it('reproduces the input text exactly', () => {
    const line = `    parts = [re.escape(p).replace(r"\\*", ".*") for p in self.patterns]  # ok`;
    expect(
      highlightLine(line)
        .tokens.map((t) => t.text)
        .join(''),
    ).toBe(line);
  });
});
