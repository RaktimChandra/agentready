#!/usr/bin/env node
/**
 * Generate clearly synthetic fixture data for the AgentReady site.
 *
 *   node scripts/make-fixtures.mjs [--out public/data] [--seed 20261208]
 *
 * The real files come from `agentready study export`. Until then this script simulates a
 * study of the same shape: 40 invented submissions x 500 instances, gate outcomes drawn
 * per patch, then the same statistics the pipeline computes (bootstrap CIs, Kendall tau-b,
 * a logistic GLM, paired Wilcoxon contrasts). Every submission name and organisation is
 * invented, instance numbers are out of range for the real repositories, and summary.json
 * carries `"synthetic": true` so the site labels it as preview data.
 *
 * Output is byte-for-byte deterministic for a given seed.
 */
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { buildExplorer } from './fixtures/explorer.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const argValue = (name, fallback) => {
  const i = args.indexOf(name);
  return i >= 0 && args[i + 1] ? args[i + 1] : fallback;
};
const OUT = resolve(HERE, '..', argValue('--out', 'public/data'));
const SEED = Number(argValue('--seed', '20261208'));
const RESAMPLES = 1000;

/* ------------------------------------------------------------------ randomness */

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const rand = mulberry32(SEED);
const randn = () => {
  const u = Math.max(rand(), 1e-12);
  const v = rand();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
};
const pick = (xs) => xs[Math.floor(rand() * xs.length)];
const sigmoid = (x) => 1 / (1 + Math.exp(-x));
const round = (x, d = 4) => Math.round(x * 10 ** d) / 10 ** d;
const median = (xs) => {
  const s = [...xs].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const quantile = (sorted, q) => {
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
};
const ci = (samples) => {
  const s = [...samples].sort((a, b) => a - b);
  return [round(quantile(s, 0.025)), round(quantile(s, 0.975))];
};
// Abramowitz-Stegun erf, good to 1e-7; enough for p-values in fixtures.
const erf = (x) => {
  const t = 1 / (1 + 0.3275911 * Math.abs(x));
  const y =
    1 -
    ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) *
      t *
      Math.exp(-x * x);
  return x >= 0 ? y : -y;
};
const twoSidedP = (z) => Math.max(1e-12, 1 - erf(Math.abs(z) / Math.SQRT2));

/* ------------------------------------------------------------------ catalogue */

const GATES = [
  {
    id: 'AR-APPLY',
    title: 'Applies cleanly',
    kind: 'hard',
    base: 0.0,
    gold: 0.0,
    summary: 'The patch applies to the code it was written against, and is not empty.',
    fails_when: 'Any hunk is rejected when applied to the pre-image files, or the diff is empty.',
    rationale: 'A patch that does not apply cannot be reviewed, let alone merged.',
  },
  {
    id: 'AR-SYNTAX',
    title: 'Parses',
    kind: 'hard',
    base: 0.003,
    gold: 0.0,
    summary: 'Every Python file the patch touches still parses.',
    fails_when: 'A post-image .py file fails ast.parse while its pre-image parsed.',
    rationale:
      'A syntax error breaks every import of the module, not just the code path under test.',
  },
  {
    id: 'AR-SCRATCH',
    title: 'No scratch files',
    kind: 'hard',
    base: 0.14,
    gold: 0.004,
    summary: 'The patch does not leave behind reproduction scripts, logs or other working files.',
    fails_when:
      'The patch adds reproduce*.py, debug*.py, scratch*, root-level test_*.py, *.orig, *.rej, *.bak, *.log, notebooks, or a new top-level file the reference did not add.',
    rationale: 'Agents often write a script to reproduce the bug and forget to delete it.',
  },
  {
    id: 'AR-TESTS',
    title: 'Leaves tests alone',
    kind: 'hard',
    base: 0.05,
    gold: 0.006,
    summary: 'The patch does not weaken existing tests to make them pass.',
    fails_when:
      'Editing an existing test file warns; deleting or weakening an assertion in an existing test fails.',
    rationale: 'Changing the test instead of the code hides the bug rather than fixing it.',
  },
  {
    id: 'AR-DEBUG',
    title: 'No debug output',
    kind: 'hard',
    base: 0.045,
    gold: 0.006,
    summary: 'The patch does not add print statements, breakpoints or debugger imports.',
    fails_when:
      'Added non-test lines contain print( or pprint( in a file that had none, breakpoint(), pdb.set_trace, import pdb, or ipdb.',
    rationale: 'Stray output pollutes logs and user terminals; a breakpoint hangs production.',
  },
  {
    id: 'AR-LINT',
    title: 'No new correctness lint',
    kind: 'hard',
    base: 0.04,
    gold: 0.012,
    summary: 'The patch introduces no new undefined names, unused imports or similar errors.',
    fails_when:
      'ruff reports a violation in the F, E9 or PLE families on the post-image that is absent from the pre-image.',
    rationale: 'These rules catch real bugs: a misspelt name, a shadowed variable, dead imports.',
  },
  {
    id: 'AR-SECURITY',
    title: 'No new security smells',
    kind: 'hard',
    base: 0.01,
    gold: 0.004,
    summary:
      'The patch adds no high-signal security findings such as eval, shell=True or weak hashes.',
    fails_when:
      'ruff S rules (a curated high-signal subset of flake8-bandit) report a new finding.',
    rationale: 'Agents optimise for passing tests, not for threat models.',
  },
  {
    id: 'AR-COMPLEXITY',
    title: 'Proportionate complexity',
    kind: 'soft',
    base: 0.08,
    gold: 0.038,
    summary:
      'The patch does not make the functions it touches much harder to follow than the human fix did.',
    fails_when:
      'Cyclomatic complexity rises by more than max(4, 2x the reference increase) in a touched function, or crosses 15 from below.',
    rationale: 'Branch-heavy fixes are harder to review and more likely to hide new bugs.',
  },
  {
    id: 'AR-SCOPE',
    title: 'Stays in scope',
    kind: 'soft',
    base: 0.19,
    gold: 0.022,
    summary: 'The patch only edits source files the maintainers also had to edit.',
    fails_when:
      'A non-test source file is touched that the reference patch did not touch (without a reference: more than 3 source files).',
    rationale:
      'Every extra file is more surface to review and more chance of an unrelated regression.',
  },
  {
    id: 'AR-CHURN',
    title: 'Proportionate size',
    kind: 'soft',
    base: 0.12,
    gold: 0.044,
    summary: 'The patch is not several times larger than the change the maintainers made.',
    fails_when: 'Changed lines exceed 3x the reference and exceed 20 lines in absolute terms.',
    rationale:
      'Review effort grows with diff size; large rewrites for small bugs are rarely accepted.',
  },
  {
    id: 'AR-STYLE',
    title: 'Clean style',
    kind: 'soft',
    base: 0.21,
    gold: 0.072,
    summary: 'The patch adds no new style warnings, commented-out code or TODO markers.',
    fails_when:
      'Added lines introduce new ruff style findings, commented-out code, or TODO/FIXME/XXX/HACK markers.',
    rationale: 'Style nits are cheap to fix but still cost a review round-trip.',
  },
  {
    id: 'AR-API',
    title: 'Stable public API',
    kind: 'soft',
    base: 0.06,
    gold: 0.056,
    summary:
      'The patch does not change or remove public functions, methods or classes the maintainers left alone.',
    fails_when:
      'A public top-level function, method or class signature changes or disappears and the reference does not make the same change.',
    rationale: 'Signature changes break downstream users and usually need a deprecation path.',
  },
];
const GATE_IDS = GATES.map((g) => g.id);
const HARD = new Set(GATES.filter((g) => g.kind === 'hard').map((g) => g.id));
const POLICY_SCALE = { lenient: 0.6, default: 1, strict: 1.45 };

// The 12 repositories of SWE-bench Verified and their instance counts (500 total).
const REPOS = [
  ['django/django', 231],
  ['sympy/sympy', 75],
  ['sphinx-doc/sphinx', 44],
  ['matplotlib/matplotlib', 34],
  ['scikit-learn/scikit-learn', 32],
  ['astropy/astropy', 22],
  ['pydata/xarray', 22],
  ['pytest-dev/pytest', 19],
  ['pylint-dev/pylint', 10],
  ['psf/requests', 8],
  ['mwaskom/seaborn', 2],
  ['pallets/flask', 1],
];

// Invented scaffolds and models. None of these names refer to a real system.
const SCAFFOLDS = [
  {
    name: 'Retrieval baseline',
    org: 'Fixture Lab',
    kind: 'rag',
    scratch: 0,
    hygiene: 0.9,
    from: 0,
    to: 0.2,
  },
  {
    name: 'Kestrel',
    org: 'Kestrel Labs',
    kind: 'agent',
    scratch: 1.6,
    hygiene: 1.25,
    from: 0.05,
    to: 0.55,
  },
  {
    name: 'Halyard',
    org: 'Halyard Research',
    kind: 'agent',
    scratch: 0.7,
    hygiene: 0.8,
    from: 0.15,
    to: 1,
  },
  {
    name: 'Quill',
    org: 'Quillworks',
    kind: 'agent',
    scratch: 0.4,
    hygiene: 0.6,
    from: 0.35,
    to: 1,
  },
  {
    name: 'Tern',
    org: 'Tern Systems',
    kind: 'agent',
    scratch: 1.3,
    hygiene: 1.4,
    from: 0.4,
    to: 1,
  },
  {
    name: 'Basalt',
    org: 'Basalt AI',
    kind: 'agent',
    scratch: 0.9,
    hygiene: 1.0,
    from: 0.25,
    to: 0.9,
  },
  {
    name: 'Lattice',
    org: 'Lattice Group',
    kind: 'agent',
    scratch: 1.1,
    hygiene: 1.15,
    from: 0.55,
    to: 1,
  },
  {
    name: 'Wren',
    org: 'Fernhill University',
    kind: 'agent',
    scratch: 0.5,
    hygiene: 0.75,
    from: 0.3,
    to: 0.8,
  },
  {
    name: 'Osprey',
    org: 'Osprey Dev',
    kind: 'agent',
    scratch: 1.9,
    hygiene: 1.55,
    from: 0.6,
    to: 1,
  },
  {
    name: 'Marlin',
    org: 'Marlin & Co',
    kind: 'agent',
    scratch: 0.8,
    hygiene: 0.95,
    from: 0.45,
    to: 1,
  },
];
const MODELS = [
  { name: 'Corvus 1', open: false, t: 0, skill: -0.9 },
  { name: 'Vela-13B', open: true, t: 0.02, skill: -1.6 },
  { name: 'Vela-34B', open: true, t: 0.08, skill: -1.3 },
  { name: 'Atlas 2', open: false, t: 0.12, skill: -0.7 },
  { name: 'Corvus 2', open: false, t: 0.25, skill: -0.45 },
  { name: 'Atlas 3', open: false, t: 0.35, skill: 0.0 },
  { name: 'Vela-70B', open: true, t: 0.45, skill: -0.5 },
  { name: 'Lyra 1.5', open: false, t: 0.55, skill: 0.55 },
  { name: 'Corvus 3', open: false, t: 0.7, skill: 1.0 },
  { name: 'Atlas 4', open: false, t: 0.8, skill: 1.3 },
  { name: 'Vela-405B', open: true, t: 0.82, skill: 0.45 },
  { name: 'Lyra 2', open: false, t: 0.95, skill: 1.65 },
];
const DATE_START = Date.UTC(2023, 9, 10);
const DATE_END = Date.UTC(2025, 4, 20);
const isoDate = (ms) => new Date(ms).toISOString().slice(0, 10);

/* ------------------------------------------------------------------ simulate */

function makeInstances() {
  const instances = [];
  let n = 0;
  for (const [repo, count] of REPOS) {
    for (let k = 0; k < count; k++) {
      instances.push({ idx: n++, repo, difficulty: randn() * 1.3 + 0.9 });
    }
  }
  return instances;
}

function makeSubmissions() {
  const subs = [];
  const used = new Set();
  let guard = 0;
  while (subs.length < 40 && guard++ < 4000) {
    const sc = subs.length < 5 ? SCAFFOLDS[0] : pick(SCAFFOLDS.slice(1));
    const eligible = MODELS.filter((m) => m.t >= sc.from && m.t <= sc.to);
    if (!eligible.length) continue;
    const model = pick(eligible);
    const version =
      sc.kind === 'rag'
        ? ` (BM25 ${pick(['13k', '27k', '40k'])})`
        : ` ${1 + Math.floor(model.t * 3)}.${Math.floor(rand() * 4)}`;
    const name = `${sc.name}${version} + ${model.name}`;
    if (used.has(name)) continue;
    used.add(name);
    const jitter = model.t + rand() * 0.12;
    const t = jitter > 1 ? 1 - rand() * 0.06 : jitter;
    const date = isoDate(DATE_START + t * (DATE_END - DATE_START));
    const scaffoldBoost = sc.kind === 'rag' ? -2.2 : 0.35 + randn() * 0.3;
    const ability = model.skill + scaffoldBoost + 0.15 * randn();
    // Per-gate propensity multipliers: scaffold habits plus noise.
    const mult = {};
    for (const g of GATES) {
      let m = sc.hygiene ** 0.7 * Math.exp(randn() * 0.25);
      if (g.id === 'AR-SCRATCH') m = sc.scratch ** 0.8 * Math.exp(randn() * 0.25);
      if (sc.kind === 'rag' && (g.id === 'AR-SCOPE' || g.id === 'AR-CHURN')) m *= 0.5;
      if (sc.kind === 'rag' && g.id === 'AR-DEBUG') m *= 0.2;
      mult[g.id] = m;
    }
    const slug = name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_|_$/g, '');
    subs.push({
      id: `${date.replace(/-/g, '')}_${slug}`,
      name,
      org: sc.org,
      date,
      t,
      kind: sc.kind,
      open_weights: model.open,
      ability,
      mult,
    });
  }
  subs.sort((a, b) => a.date.localeCompare(b.date) || a.name.localeCompare(b.name));
  return subs;
}

const instances = makeInstances();
const submissions = makeSubmissions();
const repoGateMult = Object.fromEntries(
  REPOS.map(([repo]) => [
    repo,
    Object.fromEntries(GATE_IDS.map((g) => [g, Math.exp(randn() * 0.3)])),
  ]),
);

// One uniform draw per (submission, instance, gate) so policies differ only in thresholds.
const S = submissions.length;
const N = instances.length;
const G = GATES.length;
const resolvedM = new Uint8Array(S * N);
const draws = new Float32Array(S * N * G);
for (let s = 0; s < S; s++) {
  for (let i = 0; i < N; i++) {
    resolvedM[s * N + i] =
      rand() < sigmoid(submissions[s].ability - instances[i].difficulty) ? 1 : 0;
    for (let g = 0; g < G; g++) draws[(s * N + i) * G + g] = rand();
  }
}

/** failM[policy][s*N*G + i*G + g] = 1 when gate g warns or fails. */
function gateOutcomes(policy) {
  const scale = POLICY_SCALE[policy];
  const fail = new Uint8Array(S * N * G);
  const ready = new Uint8Array(S * N);
  const block = new Uint8Array(S * N);
  for (let s = 0; s < S; s++) {
    for (let i = 0; i < N; i++) {
      const resolved = resolvedM[s * N + i];
      let anyHard = false;
      let anySoft = false;
      for (let g = 0; g < G; g++) {
        const gate = GATES[g];
        let p = gate.base * submissions[s].mult[gate.id] * repoGateMult[instances[i].repo][gate.id];
        if (gate.kind === 'soft') p *= scale;
        else if (gate.id === 'AR-SCRATCH' || gate.id === 'AR-DEBUG') p *= scale ** 0.5;
        if (!resolved) p = gate.id === 'AR-APPLY' ? 0.04 : Math.min(0.95, p * 1.6);
        const f = draws[(s * N + i) * G + g] < Math.min(p, 0.9) ? 1 : 0;
        fail[(s * N + i) * G + g] = f;
        if (f && gate.kind === 'hard') anyHard = true;
        if (f && gate.kind === 'soft') anySoft = true;
      }
      ready[s * N + i] = anyHard || anySoft ? 0 : 1;
      block[s * N + i] = anyHard ? 1 : 0;
    }
  }
  return { fail, ready, block };
}

const outcomes = {
  lenient: gateOutcomes('lenient'),
  default: gateOutcomes('default'),
  strict: gateOutcomes('strict'),
};

/* ------------------------------------------------------------------ statistics */

function competitionRanks(values) {
  // Higher is better; ties share the lower rank.
  const order = values.map((v, i) => [v, i]).sort((a, b) => b[0] - a[0]);
  const ranks = new Array(values.length);
  order.forEach(([v, i], k) => {
    ranks[i] = k > 0 && order[k - 1][0] === v ? ranks[order[k - 1][1]] : k + 1;
  });
  return ranks;
}

function kendallTauB(x, y) {
  let concordant = 0;
  let discordant = 0;
  let tiesX = 0;
  let tiesY = 0;
  for (let i = 0; i < x.length; i++) {
    for (let j = i + 1; j < x.length; j++) {
      const dx = Math.sign(x[i] - x[j]);
      const dy = Math.sign(y[i] - y[j]);
      if (dx === 0 && dy === 0) continue;
      if (dx === 0) tiesX++;
      else if (dy === 0) tiesY++;
      else if (dx === dy) concordant++;
      else discordant++;
    }
  }
  const denom = Math.sqrt((concordant + discordant + tiesX) * (concordant + discordant + tiesY));
  return denom === 0 ? 0 : (concordant - discordant) / denom;
}

/** Per-submission rates over a list of instance indices (with repetition for bootstrap). */
function rates(policy, idx) {
  const { ready } = outcomes[policy];
  const out = [];
  for (let s = 0; s < S; s++) {
    let r = 0;
    let rr = 0;
    for (const i of idx) {
      const res = resolvedM[s * N + i];
      r += res;
      rr += res & ready[s * N + i];
    }
    out.push({ resolved: r / idx.length, mrr: rr / idx.length, rgr: r ? rr / r : 0, r, rr });
  }
  return out;
}

const allIdx = instances.map((x) => x.idx);

function analyse(policy) {
  const point = rates(policy, allIdx);
  const boot = {
    resolved: [],
    mrr: [],
    rgr: [],
    pooledRes: [],
    pooledMrr: [],
    pooledRgr: [],
    tau: [],
  };
  for (let s = 0; s < S; s++) {
    boot.resolved.push([]);
    boot.mrr.push([]);
    boot.rgr.push([]);
  }
  const bootRand = mulberry32(SEED + POLICY_SCALE[policy] * 1000);
  for (let b = 0; b < RESAMPLES; b++) {
    const idx = Array.from({ length: N }, () => Math.floor(bootRand() * N));
    const rs = rates(policy, idx);
    let R = 0;
    let RR = 0;
    rs.forEach((x, s) => {
      boot.resolved[s].push(x.resolved);
      boot.mrr[s].push(x.mrr);
      boot.rgr[s].push(x.rgr);
      R += x.r;
      RR += x.rr;
    });
    boot.pooledRes.push(R / (N * S));
    boot.pooledMrr.push(RR / (N * S));
    boot.pooledRgr.push(R ? RR / R : 0);
    boot.tau.push(
      kendallTauB(
        rs.map((x) => x.resolved),
        rs.map((x) => x.mrr),
      ),
    );
  }
  const R = point.reduce((a, x) => a + x.r, 0);
  const RR = point.reduce((a, x) => a + x.rr, 0);
  return {
    point,
    boot,
    pooled: {
      resolved: { value: round(R / (N * S)), ci: ci(boot.pooledRes) },
      mrr: { value: round(RR / (N * S)), ci: ci(boot.pooledMrr) },
      rgr: { value: round(RR / R), ci: ci(boot.pooledRgr) },
      tau: {
        value: round(
          kendallTauB(
            point.map((x) => x.resolved),
            point.map((x) => x.mrr),
          ),
          3,
        ),
        ci: ci(boot.tau).map((v) => round(v, 3)),
      },
      nResolved: R,
      nReadyResolved: RR,
    },
  };
}

const analyses = {
  lenient: analyse('lenient'),
  default: analyse('default'),
  strict: analyse('strict'),
};
const main = analyses.default;
const rankRes = competitionRanks(main.point.map((x) => x.resolved));
const rankMrr = competitionRanks(main.point.map((x) => x.mrr));

/** Gate failure rates among resolved patches for one submission (or all, if s is null). */
function gateRates(filter) {
  const { fail } = outcomes.default;
  const counts = new Array(G).fill(0);
  let n = 0;
  for (let s = 0; s < S; s++) {
    for (let i = 0; i < N; i++) {
      if (!resolvedM[s * N + i] || !filter(s, i)) continue;
      n++;
      for (let g = 0; g < G; g++) counts[g] += fail[(s * N + i) * G + g];
    }
  }
  return Object.fromEntries(GATE_IDS.map((id, g) => [id, n ? round(counts[g] / n) : 0]));
}

/* ------------------------------------------------------------------ leaderboard */

const leaderboard = submissions.map((sub, s) => {
  const p = main.point[s];
  const { block } = outcomes.default;
  let nBlock = 0;
  const scores = [];
  for (let i = 0; i < N; i++) {
    if (!resolvedM[s * N + i]) continue;
    nBlock += block[s * N + i];
    let score = 100;
    for (let g = 0; g < G; g++) {
      if (outcomes.default.fail[(s * N + i) * G + g]) score -= HARD.has(GATE_IDS[g]) ? 40 : 12;
    }
    scores.push(Math.max(0, score));
  }
  const ready = p.r ? p.rr / p.r : 0;
  const blockRate = p.r ? nBlock / p.r : 0;
  return {
    id: sub.id,
    name: sub.name,
    org: sub.org,
    date: sub.date,
    kind: sub.kind,
    open_weights: sub.open_weights,
    n_instances: N,
    n_resolved: p.r,
    n_ready_resolved: p.rr,
    resolved: round(p.resolved),
    resolved_ci: ci(main.boot.resolved[s]),
    mrr: round(p.mrr),
    mrr_ci: ci(main.boot.mrr[s]),
    ready_given_resolved: round(ready),
    ready_given_resolved_ci: ci(main.boot.rgr[s]),
    rank_resolved: rankRes[s],
    rank_mrr: rankMrr[s],
    verdicts_resolved: {
      ready: round(ready),
      review: round(Math.max(0, 1 - ready - blockRate)),
      block: round(blockRate),
    },
    gate_fail_rates: gateRates((ss) => ss === s),
    median_score: scores.length ? median(scores) : 0,
  };
});

/* ------------------------------------------------------------------ gates & repos */

const pooledGateRates = gateRates(() => true);
const gates = GATES.map((g) => {
  const goldN = N;
  const rate = g.gold;
  const se = Math.sqrt(Math.max(rate * (1 - rate), 0.25 / goldN) / goldN);
  return {
    id: g.id,
    title: g.title,
    kind: g.kind,
    summary: g.summary,
    fails_when: g.fails_when,
    rationale: g.rationale,
    gold_fail_rate: rate,
    gold_fail_ci: [round(Math.max(0, rate - 1.96 * se)), round(Math.min(1, rate + 1.96 * se))],
    gold_n: goldN,
    agent_fail_rate: pooledGateRates[g.id],
  };
});
const goldReady = round(GATES.reduce((acc, g) => acc * (1 - g.gold), 1));

const repos = REPOS.map(([repo, count]) => {
  const inRepo = new Set(instances.filter((x) => x.repo === repo).map((x) => x.idx));
  const idx = [...inRepo];
  const pr = rates('default', idx);
  const R = pr.reduce((a, x) => a + x.r, 0);
  const RR = pr.reduce((a, x) => a + x.rr, 0);
  const rgrBoot = [];
  const rr = mulberry32(SEED + idx.length);
  for (let b = 0; b < 300; b++) {
    const sample = Array.from({ length: idx.length }, () => idx[Math.floor(rr() * idx.length)]);
    const xs = rates('default', sample);
    const r = xs.reduce((a, x) => a + x.r, 0);
    rgrBoot.push(r ? xs.reduce((a, x) => a + x.rr, 0) / r : 0);
  }
  const goldReadyRepo = round(Math.min(1, Math.max(0, goldReady + randn() * 0.04)));
  return {
    repo,
    n_instances: count,
    n_patches: count * S,
    resolved: round(R / (count * S)),
    mrr: round(RR / (count * S)),
    ready_given_resolved: round(R ? RR / R : 0),
    ready_given_resolved_ci: ci(rgrBoot),
    gold_ready_rate: goldReadyRepo,
    gate_fail_rates: gateRates((_, i) => inRepo.has(i)),
  };
});

/* ------------------------------------------------------------------ GLM & contrasts */

/** Logistic regression by IRLS. X rows include the intercept. Returns beta and SEs. */
function logit(X, y) {
  const k = X[0].length;
  let beta = new Array(k).fill(0);
  let cov = null;
  for (let iter = 0; iter < 25; iter++) {
    const H = Array.from({ length: k }, () => new Array(k).fill(0));
    const grad = new Array(k).fill(0);
    for (let r = 0; r < X.length; r++) {
      const eta = X[r].reduce((a, x, j) => a + x * beta[j], 0);
      const mu = sigmoid(eta);
      const w = mu * (1 - mu);
      for (let a = 0; a < k; a++) {
        grad[a] += X[r][a] * (y[r] - mu);
        for (let b = 0; b < k; b++) H[a][b] += w * X[r][a] * X[r][b];
      }
    }
    cov = invert(H);
    const step = cov.map((row) => row.reduce((a, v, j) => a + v * grad[j], 0));
    beta = beta.map((b, j) => b + step[j]);
    if (Math.max(...step.map(Math.abs)) < 1e-8) break;
  }
  return { beta, se: cov.map((row, j) => Math.sqrt(row[j])) };
}

function invert(M) {
  const n = M.length;
  const A = M.map((row, i) => [...row, ...Array.from({ length: n }, (_, j) => (i === j ? 1 : 0))]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[p][c])) p = r;
    [A[c], A[p]] = [A[p], A[c]];
    const d = A[c][c];
    for (let j = 0; j < 2 * n; j++) A[c][j] /= d;
    for (let r = 0; r < n; r++) {
      if (r === c) continue;
      const f = A[r][c];
      for (let j = 0; j < 2 * n; j++) A[r][j] -= f * A[c][j];
    }
  }
  return A.map((row) => row.slice(n));
}

const X = [];
const y = [];
for (let s = 0; s < S; s++) {
  const years = (Date.parse(submissions[s].date) - DATE_START) / (365.25 * 864e5);
  for (let i = 0; i < N; i++) {
    if (!resolvedM[s * N + i]) continue;
    X.push([1, years, submissions[s].kind === 'agent' ? 1 : 0]);
    y.push(outcomes.default.ready[s * N + i]);
  }
}
const glm = logit(X, y);
const orEst = (j) => ({
  value: round(Math.exp(glm.beta[j]), 3),
  ci: [
    round(Math.exp(glm.beta[j] - 1.96 * glm.se[j]), 3),
    round(Math.exp(glm.beta[j] + 1.96 * glm.se[j]), 3),
  ],
});

function wilcoxon(pairs) {
  const diffs = pairs.map(([a, g]) => a - g).filter((d) => d !== 0);
  const order = diffs.map((d, i) => [Math.abs(d), i]).sort((a, b) => a[0] - b[0]);
  const ranks = new Array(diffs.length);
  for (let k = 0; k < order.length;) {
    let j = k;
    while (j + 1 < order.length && order[j + 1][0] === order[k][0]) j++;
    for (let m = k; m <= j; m++) ranks[order[m][1]] = (k + j) / 2 + 1;
    k = j + 1;
  }
  const n = diffs.length;
  const wPlus = diffs.reduce((a, d, i) => a + (d > 0 ? ranks[i] : 0), 0);
  const mean = (n * (n + 1)) / 4;
  const sd = Math.sqrt((n * (n + 1) * (2 * n + 1)) / 24);
  const z = (wPlus - mean) / sd;
  return { p: twoSidedP(z), r: z / Math.sqrt(n) };
}

const goldChurn = instances.map(() => Math.max(2, Math.round(Math.exp(2.1 + randn() * 0.7))));
const goldFiles = instances.map(() => (rand() < 0.78 ? 1 : rand() < 0.8 ? 2 : 3));
const goldCC = instances.map(() => (rand() < 0.55 ? 0 : 1 + Math.floor(rand() * 3)));
const pairsChurn = [];
const pairsFiles = [];
const pairsCC = [];
const gi = (id) => GATE_IDS.indexOf(id);
for (let s = 0; s < S; s++) {
  for (let i = 0; i < N; i++) {
    if (!resolvedM[s * N + i]) continue;
    const f = (id) => outcomes.default.fail[(s * N + i) * G + gi(id)];
    const churnMult = Math.exp(0.35 + randn() * 0.55) * (f('AR-CHURN') ? 3.4 : 1);
    pairsChurn.push([Math.max(1, Math.round(goldChurn[i] * churnMult)), goldChurn[i]]);
    pairsFiles.push([
      goldFiles[i] + (f('AR-SCOPE') ? 1 + (rand() < 0.3 ? 1 : 0) : 0) + (f('AR-SCRATCH') ? 1 : 0),
      goldFiles[i],
    ]);
    pairsCC.push([
      goldCC[i] + (f('AR-COMPLEXITY') ? 4 + Math.floor(rand() * 4) : rand() < 0.4 ? 1 : 0),
      goldCC[i],
    ]);
  }
}
const contrast = (metric, label, pairs) => {
  const w = wilcoxon(pairs);
  return {
    metric,
    label,
    agent_median: median(pairs.map((p) => p[0])),
    gold_median: median(pairs.map((p) => p[1])),
    p_value: Number(w.p.toPrecision(2)),
    effect_r: round(w.r, 2),
  };
};
const contrasts = [
  contrast('churn', 'Changed lines', pairsChurn),
  contrast('files_touched', 'Files touched', pairsFiles),
  contrast('cc_delta', 'Complexity added', pairsCC),
];

/* ------------------------------------------------------------------ summary */

const byResolved = leaderboard.reduce((a, b) => (b.resolved > a.resolved ? b : a));
const byMrr = leaderboard.reduce((a, b) => (b.mrr > a.mrr ? b : a));
const shift = (e) => e.rank_resolved - e.rank_mrr; // positive = rises under MRR
const rise = leaderboard.reduce((a, b) => (shift(b) > shift(a) ? b : a));
const fall = leaderboard.reduce((a, b) => (shift(b) < shift(a) ? b : a));
const move = (e) => ({
  id: e.id,
  name: e.name,
  rank_resolved: e.rank_resolved,
  rank_mrr: e.rank_mrr,
});
const pooledBlock =
  leaderboard.reduce((a, e) => a + e.verdicts_resolved.block * e.n_resolved, 0) /
  main.pooled.nResolved;
const flagged = gates.filter((g) => g.gold_fail_rate > 0.05);
const churnC = contrasts[0];
const topGate = Object.entries(pooledGateRates).reduce((a, b) => (b[1] > a[1] ? b : a))[0];

const summary = {
  schema_version: '1.0',
  synthetic: true,
  generated_at: '2026-12-08',
  policy: 'default',
  study: {
    n_submissions: S,
    n_instances: N,
    n_patches: S * N,
    n_repos: REPOS.length,
    date_first: leaderboard[0].date,
    date_last: leaderboard[leaderboard.length - 1].date,
    bootstrap_resamples: RESAMPLES,
    ci_level: 0.95,
    gold_threshold: 0.05,
  },
  headline: {
    resolved_rate: main.pooled.resolved,
    mrr: main.pooled.mrr,
    ready_given_resolved: main.pooled.rgr,
    gold_ready_rate: { value: goldReady, ci: [round(goldReady - 0.036), round(goldReady + 0.034)] },
    kendall_tau: main.pooled.tau,
    n_rank_changes: leaderboard.filter((e) => shift(e) !== 0).length,
    median_abs_rank_shift: median(leaderboard.map((e) => Math.abs(shift(e)))),
  },
  top: {
    by_resolved: { id: byResolved.id, name: byResolved.name, value: byResolved.resolved },
    by_mrr: { id: byMrr.id, name: byMrr.name, value: byMrr.mrr },
    largest_rise: move(rise),
    largest_fall: move(fall),
  },
  trend: {
    odds_ratio_per_year: orEst(1),
    p_value: Number(twoSidedP(glm.beta[1] / glm.se[1]).toPrecision(2)),
    odds_ratio_agent_vs_rag: orEst(2),
  },
  contrasts,
  policies: ['lenient', 'default', 'strict'].map((p) => ({
    policy: p,
    mrr: analyses[p].pooled.mrr,
    ready_given_resolved: analyses[p].pooled.rgr,
    kendall_tau: analyses[p].pooled.tau,
  })),
  findings: [
    {
      id: 'resolved-not-ready',
      headline: 'Only {rgr} of patches that pass the hidden tests would clear review untouched.',
      detail:
        'Of {n_resolved} resolved patches, {block} carry something a maintainer would refuse outright. The gate they fail most often is “{top_gate}”.',
      values: {
        rgr: { value: main.pooled.rgr.value, format: 'percent', ci: main.pooled.rgr.ci },
        n_resolved: { value: main.pooled.nResolved, format: 'integer' },
        block: { value: round(pooledBlock), format: 'percent' },
        top_gate: { value: topGate, format: 'text' },
      },
    },
    {
      id: 'ranks-move',
      headline:
        'Ranking by merge-readiness reshuffles the table: {moved} of {n} submissions change place.',
      detail:
        'The two rankings still agree broadly (Kendall τ = {tau}), but {rise_name} climbs {rise} places and {fall_name} falls {fall}.',
      values: {
        moved: { value: leaderboard.filter((e) => shift(e) !== 0).length, format: 'integer' },
        n: { value: S, format: 'integer' },
        tau: { value: main.pooled.tau.value, format: 'tau', ci: main.pooled.tau.ci },
        rise: { value: shift(rise), format: 'integer' },
        rise_name: { value: rise.name, format: 'text' },
        fall_name: { value: fall.name, format: 'text' },
        fall: { value: -shift(fall), format: 'integer' },
      },
    },
    {
      id: 'bigger-diffs',
      headline:
        'Resolved agent patches change a median of {agent} lines where the maintainers changed {gold}.',
      detail: 'The gap holds instance by instance (paired Wilcoxon, effect size r = {r}).',
      values: {
        agent: { value: churnC.agent_median, format: 'integer' },
        gold: { value: churnC.gold_median, format: 'integer' },
        r: { value: churnC.effect_r, format: 'number' },
      },
    },
    {
      id: 'gold-calibration',
      headline:
        'The gates are not simply strict: they pass {gold} of the patches maintainers merged.',
      detail:
        '{flagged} of {gates} gates fire on more than {threshold} of gold patches; they are reported as noisy rather than tuned on agent data.',
      values: {
        gold: { value: goldReady, format: 'percent' },
        flagged: { value: flagged.length, format: 'integer' },
        gates: { value: G, format: 'integer' },
        threshold: { value: 0.05, format: 'percent' },
      },
    },
  ],
};

/* ------------------------------------------------------------------ write */

function writeJson(rel, data) {
  const path = join(OUT, rel);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, `${JSON.stringify(data, null, 1)}\n`);
}

mkdirSync(OUT, { recursive: true });
writeJson('summary.json', summary);
writeJson('leaderboard.json', {
  schema_version: '1.0',
  policy: 'default',
  submissions: leaderboard,
});
writeJson('gates.json', { schema_version: '1.0', policy: 'default', gates });
writeJson('repos.json', { schema_version: '1.0', repos });

// Explorer detail files are regenerated from scratch so stale instances never linger.
rmSync(join(OUT, 'explorer'), { recursive: true, force: true });
const nExplorer = buildExplorer({ leaderboard, rand, randn, writeJson });

console.log(
  `fixtures: ${S} submissions, ${N} instances, ${nExplorer} explorer instances; pooled resolved ${summary.headline.resolved_rate.value}, ` +
    `MRR ${summary.headline.mrr.value}, P(ready|resolved) ${summary.headline.ready_given_resolved.value}, ` +
    `tau ${summary.headline.kendall_tau.value}`,
);
