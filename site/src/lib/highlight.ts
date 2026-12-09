/**
 * A small, dependency-free Python tokenizer for diff lines. It is line-oriented (diffs are
 * read a line at a time) and carries only one piece of state across lines: whether a
 * triple-quoted string is still open.
 */

export type TokenType =
  'plain' | 'keyword' | 'builtin' | 'string' | 'comment' | 'number' | 'def' | 'decorator' | 'self';

export interface Token {
  type: TokenType;
  text: string;
}

export interface HighlightState {
  /** Closing delimiter of an open triple-quoted string, if any. */
  openString: '"""' | "'''" | null;
}

export const INITIAL_STATE: HighlightState = { openString: null };

const KEYWORDS = new Set([
  'False',
  'None',
  'True',
  'and',
  'as',
  'assert',
  'async',
  'await',
  'break',
  'class',
  'continue',
  'def',
  'del',
  'elif',
  'else',
  'except',
  'finally',
  'for',
  'from',
  'global',
  'if',
  'import',
  'in',
  'is',
  'lambda',
  'nonlocal',
  'not',
  'or',
  'pass',
  'raise',
  'return',
  'try',
  'while',
  'with',
  'yield',
  'match',
  'case',
]);

const BUILTINS = new Set([
  'abs',
  'all',
  'any',
  'bool',
  'bytes',
  'callable',
  'dict',
  'dir',
  'enumerate',
  'eval',
  'exec',
  'filter',
  'float',
  'format',
  'frozenset',
  'getattr',
  'hasattr',
  'hash',
  'id',
  'int',
  'isinstance',
  'issubclass',
  'iter',
  'len',
  'list',
  'map',
  'max',
  'min',
  'next',
  'object',
  'open',
  'print',
  'property',
  'range',
  'repr',
  'reversed',
  'round',
  'set',
  'setattr',
  'slice',
  'sorted',
  'staticmethod',
  'classmethod',
  'str',
  'sum',
  'super',
  'tuple',
  'type',
  'vars',
  'zip',
  'breakpoint',
  'NotImplemented',
  'Exception',
  'ValueError',
  'TypeError',
  'KeyError',
  'AttributeError',
  'ImportError',
  'ModuleNotFoundError',
  'LookupError',
  'RuntimeError',
  'ConnectionError',
  'IndexError',
  'StopIteration',
  'OSError',
  'NotImplementedError',
]);

const NUMBER_RE =
  /^(?:0[xX][\da-fA-F_]+|0[oO][0-7_]+|0[bB][01_]+|(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?[jJ]?)/;
const IDENT_RE = /^[A-Za-z_][A-Za-z0-9_]*/;
const PREFIX_RE = /^[rRbBuUfF]{1,2}(?=['"])/;

function push(out: Token[], type: TokenType, text: string) {
  if (!text) return;
  const last = out[out.length - 1];
  if (last && last.type === type) last.text += text;
  else out.push({ type, text });
}

/** Scan a single- or triple-quoted string starting at `i` (at the quote). Returns end index. */
function scanString(line: string, i: number): { end: number; open: '"""' | "'''" | null } {
  const q = line[i] ?? '"';
  const triple = line.startsWith(q.repeat(3), i);
  if (triple) {
    const delim = q.repeat(3) as '"""' | "'''";
    const close = line.indexOf(delim, i + 3);
    return close === -1 ? { end: line.length, open: delim } : { end: close + 3, open: null };
  }
  let j = i + 1;
  while (j < line.length) {
    const c = line[j];
    if (c === '\\') j += 2;
    else if (c === q) return { end: j + 1, open: null };
    else j++;
  }
  return { end: line.length, open: null };
}

export function highlightLine(
  line: string,
  state: HighlightState = INITIAL_STATE,
): {
  tokens: Token[];
  state: HighlightState;
} {
  const out: Token[] = [];
  let i = 0;
  let open = state.openString;
  let expectDef = false;

  if (open) {
    const close = line.indexOf(open);
    if (close === -1)
      return { tokens: [{ type: 'string', text: line }], state: { openString: open } };
    push(out, 'string', line.slice(0, close + 3));
    i = close + 3;
    open = null;
  }

  while (i < line.length) {
    const rest = line.slice(i);
    const ch = line[i] ?? '';

    if (ch === '#') {
      push(out, 'comment', rest);
      break;
    }

    const prefix = PREFIX_RE.exec(rest);
    if (ch === '"' || ch === "'" || prefix) {
      const start = i;
      const at = prefix ? i + prefix[0].length : i;
      const s = scanString(line, at);
      push(out, 'string', line.slice(start, s.end));
      i = s.end;
      if (s.open) open = s.open;
      continue;
    }

    if (ch === '@' && line.slice(0, i).trim() === '') {
      const m = /^@[A-Za-z_][\w.]*/.exec(rest);
      if (m) {
        push(out, 'decorator', m[0]);
        i += m[0].length;
        continue;
      }
    }

    if (/[0-9]/.test(ch) || (ch === '.' && /[0-9]/.test(line[i + 1] ?? ''))) {
      const prev = line[i - 1] ?? '';
      const m = NUMBER_RE.exec(rest);
      if (m && !/[A-Za-z_]/.test(prev)) {
        push(out, 'number', m[0]);
        i += m[0].length;
        continue;
      }
    }

    const id = IDENT_RE.exec(rest);
    if (id) {
      const word = id[0];
      const prevChar = line.slice(0, i).trimEnd().slice(-1);
      let type: TokenType = 'plain';
      if (expectDef) {
        type = 'def';
        expectDef = false;
      } else if (KEYWORDS.has(word)) {
        type = 'keyword';
        expectDef = word === 'def' || word === 'class';
      } else if (word === 'self' || word === 'cls') {
        type = 'self';
      } else if (BUILTINS.has(word) && prevChar !== '.') {
        type = 'builtin';
      }
      push(out, type, word);
      i += word.length;
      continue;
    }

    push(out, 'plain', ch);
    i++;
  }

  return { tokens: out, state: { openString: open } };
}
