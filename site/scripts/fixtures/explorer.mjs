/**
 * Build explorer fixtures: for each invented instance, a gold patch and one patch per
 * sampled submission, each with gate statuses and findings that point at real lines of
 * the generated diff.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';

import { COMPAT_ADDITION, COMPAT_PRE, TEMPLATES } from './templates.mjs';

const HARD = new Set([
  'AR-APPLY',
  'AR-SYNTAX',
  'AR-SCRATCH',
  'AR-TESTS',
  'AR-DEBUG',
  'AR-LINT',
  'AR-SECURITY',
]);
const GATE_IDS = [
  'AR-APPLY',
  'AR-SYNTAX',
  'AR-SCRATCH',
  'AR-TESTS',
  'AR-DEBUG',
  'AR-LINT',
  'AR-SECURITY',
  'AR-COMPLEXITY',
  'AR-SCOPE',
  'AR-CHURN',
  'AR-STYLE',
  'AR-API',
];

/* ------------------------------------------------------------------ text helpers */

const fill = (text, params) =>
  text.replace(/@@(\w+)@@/g, (_, k) => {
    if (!(k in params)) throw new Error(`missing template param ${k}`);
    return params[k];
  });

const splitLines = (text) => {
  if (text === null) return [];
  const lines = text.split('\n');
  if (lines[lines.length - 1] === '') lines.pop();
  return lines;
};

function applyEdits(text, edits, params) {
  let out = text;
  for (const [from, to] of edits) {
    const f = fill(from, params);
    if (!out.includes(f)) throw new Error(`edit anchor not found: ${f.slice(0, 60)}`);
    out = out.replace(f, fill(to, params));
  }
  return out;
}

function shortHash(text) {
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h.toString(16).padStart(8, '0').slice(0, 7);
}

/* ------------------------------------------------------------------ diff */

/** Line-level LCS diff. Returns ops with 1-based line numbers on each side. */
export function lineDiff(a, b) {
  const n = a.length;
  const m = b.length;
  const dp = new Int32Array((n + 1) * (m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i * (m + 1) + j] =
        a[i] === b[j]
          ? dp[(i + 1) * (m + 1) + j + 1] + 1
          : Math.max(dp[(i + 1) * (m + 1) + j], dp[i * (m + 1) + j + 1]);
    }
  }
  const ops = [];
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) {
      ops.push({ t: ' ', text: a[i], a: i + 1, b: j + 1 });
      i++;
      j++;
    } else if (i < n && (j === m || dp[(i + 1) * (m + 1) + j] >= dp[i * (m + 1) + j + 1])) {
      ops.push({ t: '-', text: a[i], a: i + 1, b: null });
      i++;
    } else {
      ops.push({ t: '+', text: b[j], a: null, b: j + 1 });
      j++;
    }
  }
  return ops;
}

/** Render one file as a git-style unified diff with 3 lines of context. */
export function fileDiff(path, pre, post) {
  const a = splitLines(pre);
  const b = splitLines(post);
  const ops = lineDiff(a, b);
  const changed = ops.map((o, k) => (o.t !== ' ' ? k : -1)).filter((k) => k >= 0);
  const header = [`diff --git a/${path} b/${path}`];
  if (pre === null) {
    header.push(
      'new file mode 100644',
      `index 0000000..${shortHash(post)}`,
      '--- /dev/null',
      `+++ b/${path}`,
    );
  } else {
    header.push(
      `index ${shortHash(pre)}..${shortHash(post)} 100644`,
      `--- a/${path}`,
      `+++ b/${path}`,
    );
  }
  const C = 3;
  const groups = [];
  for (const k of changed) {
    const last = groups[groups.length - 1];
    if (last && k - last[1] <= 2 * C) last[1] = k;
    else groups.push([k, k]);
  }
  const body = [];
  for (const [s, e] of groups) {
    const from = Math.max(0, s - C);
    const to = Math.min(ops.length - 1, e + C);
    const slice = ops.slice(from, to + 1);
    const aLines = slice.filter((o) => o.t !== '+');
    const bLines = slice.filter((o) => o.t !== '-');
    const aStart = aLines.length ? aLines[0].a : Math.max(0, ops[from - 1]?.a ?? 0);
    const bStart = bLines.length ? bLines[0].b : 0;
    // Section heading like git: nearest def/class line above the hunk in the pre-image.
    let section = '';
    const firstA = aLines.length ? aLines[0].a - 1 : 0;
    for (let k = firstA - 1; k >= 0; k--) {
      if (/^\s*(async def|def|class) /.test(a[k])) {
        section = ` ${a[k].trimEnd()}`;
        break;
      }
    }
    body.push(`@@ -${aStart},${aLines.length} +${bStart},${bLines.length} @@${section}`);
    for (const o of slice) body.push(`${o.t}${o.text}`);
  }
  const added = ops.filter((o) => o.t === '+').map((o) => ({ line: o.b, text: o.text }));
  const removed = ops.filter((o) => o.t === '-').length;
  return { text: [...header, ...body].join('\n'), added, removed };
}

function patchOf(files) {
  const diffs = files.map((f) => ({ path: f.path, ...fileDiff(f.path, f.pre, f.post) }));
  return {
    text: `${diffs.map((d) => d.text).join('\n')}\n`,
    diffs,
    churn: diffs.reduce((a, d) => a + d.added.length + d.removed, 0),
  };
}

/* ------------------------------------------------------------------ defects */

const indentOf = (line) => line.match(/^\s*/)[0];

/** Index (0-based) of the first line of `post` that is not in `pre` at the same place. */
function firstChangedIndex(pre, post) {
  const ops = lineDiff(splitLines(pre), splitLines(post));
  const op = ops.find((o) => o.t === '+');
  return op ? op.b - 1 : 0;
}

function dumpFiles(prefix, files) {
  for (const f of files) {
    if (!f.path.endsWith('.py')) continue;
    const target = join(process.env.FIXTURE_DUMP, prefix, f.path);
    mkdirSync(dirname(target), { recursive: true });
    writeFileSync(target, f.post);
  }
}

/* ------------------------------------------------------------------ build */

export function buildExplorer({ leaderboard, rand, randn, writeJson }) {
  const sigmoid = (x) => 1 / (1 + Math.exp(-x));
  const logitF = (p) => Math.log(Math.max(p, 1e-3) / Math.max(1 - p, 1e-3));
  const hex = (n) => Array.from({ length: n }, () => Math.floor(rand() * 16).toString(16)).join('');

  const cases = [];
  TEMPLATES.forEach((tpl) => tpl.params.forEach((p) => cases.push({ tpl, p })));

  const index = [];
  let serial = 0;
  for (const { tpl, p } of cases) {
    serial++;
    const modpath = p.path
      .replace(/^(lib|src)\//, '')
      .replace(/\.py$/, '')
      .replace(/\//g, '.');
    const params = { modpath, ...p };
    const pre = fill(tpl.pre, params);
    const repoSlug = p.repo.replace('/', '__');
    const instanceId = `${repoSlug}-${99000 + serial * 37}`;
    const title = fill(tpl.title, params);
    const testPath = `tests/test_${p.path.split('/').slice(-1)[0].replace(/^_/, '')}`;
    const compatPath = `${p.path.split('/').slice(0, -1).join('/')}/_compat.py`;

    const goldPost = applyEdits(pre, tpl.gold, params);
    const goldPatch = patchOf([{ path: p.path, pre, post: goldPost }]);
    if (process.env.FIXTURE_DUMP) {
      dumpFiles(`${instanceId}/_pre`, [{ path: p.path, post: pre }]);
      dumpFiles(`${instanceId}/_gold`, [{ path: p.path, post: goldPost }]);
    }
    const gold = {
      patch: goldPatch.text,
      verdict: 'ready',
      score: 100,
      gates: Object.fromEntries(GATE_IDS.map((g) => [g, 'pass'])),
      findings: [],
    };

    const difficulty = randn() * 0.9;
    const pool = leaderboard.filter((e) => e.kind === 'agent' || rand() < 0.15);
    const count = 9 + Math.floor(rand() * 5);
    const chosen = [];
    const taken = new Set();
    while (chosen.length < Math.min(count, pool.length)) {
      const e = pool[Math.floor(rand() * pool.length)];
      if (taken.has(e.id)) continue;
      taken.add(e.id);
      chosen.push(e);
    }
    chosen.sort((x, y) => x.rank_resolved - y.rank_resolved || x.name.localeCompare(y.name));

    const submissions = chosen.map((sub) => {
      const resolved = rand() < sigmoid(logitF(sub.resolved) - difficulty);
      const base = resolved ? (rand() < 0.55 ? tpl.gold : tpl.alt) : tpl.wrong;
      let post = applyEdits(pre, base, params);
      const boost = resolved ? 1.1 : 1.5;
      const has = (g) => rand() < Math.min(0.85, sub.gate_fail_rates[g] * boost);
      const want = {
        churn: has('AR-CHURN'),
        style: has('AR-STYLE'),
        complexity: has('AR-COMPLEXITY'),
        api: has('AR-API'),
        debug: has('AR-DEBUG'),
        lint: has('AR-LINT'),
        scratch: has('AR-SCRATCH'),
        scope: has('AR-SCOPE'),
        tests: has('AR-TESTS'),
      };
      const fnName = fill(tpl.fn, params);
      if (fnName.startsWith('_')) want.api = false;
      const marks = [];
      const statuses = Object.fromEntries(GATE_IDS.map((g) => [g, 'pass']));
      const mark = (gate, severity, message, opts = {}) => {
        marks.push({
          gate,
          severity,
          message,
          rule: opts.rule ?? null,
          locate: opts.locate ?? null,
          line: opts.line ?? null,
          path: opts.path ?? p.path,
        });
        statuses[gate] =
          severity === 'block' ? 'fail' : severity === 'warn' ? 'warn' : statuses[gate];
      };

      if (want.churn)
        post = post.replace(fill(tpl.refactor[0], params), fill(tpl.refactor[1], params));

      let lines = splitLines(post);
      let k = firstChangedIndex(pre, post);
      while (k < lines.length - 1 && lines[k].trim() === '') k++;
      const ind = indentOf(lines[k] ?? '    ');
      const debugVar = fill(tpl.debugVar, params);
      const complexVar = fill(tpl.complexVar, params);

      if (want.complexity) {
        const d = lines.findIndex((l) => new RegExp(`^\\s*def ${fnName}\\(`).test(l));
        let body = d + 1;
        const first = lines[body].trim();
        if (first.startsWith('"""')) {
          const oneLine = first.length >= 6 && first.endsWith('"""');
          body++;
          if (!oneLine) {
            while (body < lines.length && !lines[body].includes('"""')) body++;
            body++;
          }
        }
        const bind = indentOf(lines[body]);
        const block = [
          `${bind}if ${complexVar} is not None and not isinstance(${complexVar}, str):`,
          `${bind}    if hasattr(${complexVar}, "__iter__"):`,
          `${bind}        ${complexVar} = list(${complexVar})`,
          `${bind}    elif callable(${complexVar}):`,
          `${bind}        ${complexVar} = ${complexVar}()`,
          `${bind}    elif ${complexVar} == 0:`,
          `${bind}        ${complexVar} = None`,
        ];
        lines.splice(body, 0, ...block);
        if (body <= k) k += block.length;
        const delta = 4 + Math.floor(rand() * 3);
        mark(
          'AR-COMPLEXITY',
          'warn',
          `Cyclomatic complexity of ${fnName}() rises by ${delta}; the reference adds at most 1.`,
          {
            locate: (t) => new RegExp(`^\\s*def ${fnName}\\(`).test(t),
          },
        );
      }
      if (want.style) {
        lines.splice(k, 0, `${ind}# TODO: handle the remaining edge cases`);
        mark('AR-STYLE', 'warn', 'Adds a TODO marker.', {
          rule: 'FIX002',
          locate: (t) => t.includes('# TODO: handle'),
        });
      }
      if (want.debug) {
        const anchor = fill(tpl.debugBefore, params);
        const at = lines.findIndex((l) => l.includes(anchor));
        if (at < 0) throw new Error(`debug anchor not found: ${anchor}`);
        lines.splice(at, 0, `${indentOf(lines[at])}print("DEBUG", ${debugVar})`);
        mark('AR-DEBUG', 'block', 'Adds a print() call to a module that had none.', {
          rule: 'T201',
          locate: (t) => t.includes('print("DEBUG"'),
        });
      }
      if (want.lint) {
        const lastImport = lines.reduce(
          (acc, l, idx) => (/^(import |from )/.test(l) ? idx : acc),
          -1,
        );
        const mod = lines.some((l) => l === 'import sys') ? 'os' : 'sys';
        lines.splice(lastImport + 1, 0, `import ${mod}`);
        mark('AR-LINT', 'block', `F401 \`${mod}\` imported but unused.`, {
          rule: 'F401',
          locate: (t) => t === `import ${mod}`,
        });
      }
      if (want.api) {
        const d = lines.findIndex((l) => new RegExp(`^\\s*def ${fnName}\\(`).test(l));
        if (d >= 0 && /\):\s*$/.test(lines[d])) {
          lines[d] = /\*\*\w+\):\s*$/.test(lines[d])
            ? lines[d].replace(/, \*\*(\w+)\):\s*$/, ', strict=False, **$1):')
            : lines[d].replace(/\):\s*$/, ', strict=False):');
          mark(
            'AR-API',
            'warn',
            `Public signature of ${fnName}() changes (new parameter strict); the reference keeps it.`,
            {
              locate: (t) => t.includes('strict=False):'),
            },
          );
        }
      }
      post = `${lines.join('\n')}\n`;

      const files = [{ path: p.path, pre, post }];
      if (want.scope) {
        files.push({ path: compatPath, pre: COMPAT_PRE, post: COMPAT_PRE + COMPAT_ADDITION });
        mark('AR-SCOPE', 'warn', `Touches ${compatPath}, which the reference patch leaves alone.`, {
          path: compatPath,
          locate: (t) => t.startsWith('def is_missing'),
        });
      }
      if (want.tests) {
        const testPre = fill(tpl.test, params);
        const drop = fill(tpl.testDrop, params);
        const testPost = testPre.replace(`${drop}\n`, '');
        files.push({ path: testPath, pre: testPre, post: testPost });
        const testName = (testPre.match(/def (test_\w+)/) ?? [])[1] ?? 'test';
        mark('AR-TESTS', 'block', `Removes an assertion from the existing test ${testName}().`, {
          path: testPath,
          line: splitLines(testPost).length,
        });
      }
      if (want.scratch) {
        const name = ['reproduce_issue.py', 'reproduce.py', 'repro_bug.py', 'test_fix.py'][
          Math.floor(rand() * 4)
        ];
        const importName = fill(tpl.importName, params);
        const script = [
          `from ${modpath} import ${importName}`,
          '',
          '# Reproduce the problem from the issue',
          `result = ${fill(tpl.repro, params)}`,
          'print("result:", result)',
          'print("Script completed successfully, no errors.")',
          '',
        ].join('\n');
        files.push({ path: name, pre: null, post: script });
        mark('AR-SCRATCH', 'block', `Adds the scratch file ${name} at the repository root.`, {
          path: name,
          line: 1,
        });
      }

      const patch = patchOf(files);
      if (process.env.FIXTURE_DUMP) dumpFiles(`${instanceId}/${sub.id}`, files);
      // Churn is judged on the finished patch against the gold patch, as the gate does.
      if (patch.churn > 3 * goldPatch.churn && patch.churn > 20) {
        const ratio = (patch.churn / goldPatch.churn).toFixed(1);
        marks.push({
          gate: 'AR-CHURN',
          severity: 'warn',
          message: `Changes ${patch.churn} lines, ${ratio}× the reference (${goldPatch.churn}).`,
          rule: null,
          path: null,
          locate: null,
        });
        statuses['AR-CHURN'] = 'warn';
      }

      const findings = marks.map((m) => {
        const file = files.find((f) => f.path === m.path);
        let line = m.line ?? null;
        if (line === null && m.locate && file) {
          const at = splitLines(file.post).findIndex(m.locate);
          line = at >= 0 ? at + 1 : null;
        }
        return {
          gate: m.gate,
          severity: m.severity,
          message: m.message,
          path: m.path,
          line,
          rule: m.rule,
        };
      });

      const hard = Object.entries(statuses).some(([g, s]) => HARD.has(g) && s === 'fail');
      const soft = Object.entries(statuses).some(([g, s]) => !HARD.has(g) && s !== 'pass');
      let score = 100;
      for (const [g, s] of Object.entries(statuses)) {
        if (s === 'fail') score -= HARD.has(g) ? 40 : 15;
        else if (s === 'warn') score -= g === 'AR-STYLE' ? 6 : 12;
      }
      return {
        submission: sub.id,
        name: sub.name,
        resolved,
        patch: patch.text,
        verdict: hard ? 'block' : soft ? 'review' : 'ready',
        score: Math.max(0, score),
        gates: statuses,
        findings,
      };
    });

    const created = new Date(Date.UTC(2019, 0, 1) + rand() * 4.5 * 365 * 864e5)
      .toISOString()
      .slice(0, 10);
    const detail = {
      schema_version: '1.0',
      instance_id: instanceId,
      repo: p.repo,
      title,
      problem: fill(tpl.problem, params),
      base_commit: hex(40),
      created_at: created,
      gold,
      submissions,
    };
    writeJson(`explorer/${instanceId}.json`, detail);
    index.push({
      instance_id: instanceId,
      repo: p.repo,
      title,
      n_submissions: submissions.length,
      n_resolved: submissions.filter((s) => s.resolved).length,
      n_ready_resolved: submissions.filter((s) => s.resolved && s.verdict === 'ready').length,
      gold_files: goldPatch.diffs.length,
      gold_changed_lines: goldPatch.churn,
    });
  }
  index.sort((a, b) => a.repo.localeCompare(b.repo) || a.instance_id.localeCompare(b.instance_id));
  writeJson('explorer/index.json', { schema_version: '1.0', instances: index });
  return index.length;
}
