/**
 * Data contract between the study pipeline (`agentready study export`) and the site.
 *
 * Every file lives in `site/public/data/` and is fetched at runtime, so the pipeline can
 * overwrite them without rebuilding the app. See `site/DATA_SCHEMA.md` for the prose version.
 *
 * Conventions used throughout:
 *  - Rates are fractions in [0, 1], never percentages.
 *  - Confidence intervals are `[lo, hi]` in the same unit as the estimate (95 % unless
 *    `summary.study.ci_level` says otherwise).
 *  - Dates are ISO `YYYY-MM-DD` strings.
 *  - Ranks are 1-based; 1 is best. Ties share the lower rank ("competition" ranking).
 */

export type Rate = number;
export type CI = readonly [lo: number, hi: number];
export type ISODate = string;

export const GATE_IDS = [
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
] as const;

export type GateId = (typeof GATE_IDS)[number];
export type GateKind = 'hard' | 'soft';
export type GateStatus = 'pass' | 'warn' | 'fail' | 'skip';
export type Verdict = 'ready' | 'review' | 'block';
export type Severity = 'block' | 'warn' | 'info';
export type SubmissionKind = 'rag' | 'agent';
export type PolicyName = 'lenient' | 'default' | 'strict';

/** A point estimate with its confidence interval. */
export interface Estimate {
  value: number;
  ci: CI;
}

/* ------------------------------------------------------------------ summary.json */

export interface SubmissionRef {
  id: string;
  name: string;
  value: Rate;
}

export interface RankMove {
  id: string;
  name: string;
  rank_resolved: number;
  rank_mrr: number;
}

/** How a number in a finding template is formatted. */
export type ValueFormat =
  | 'percent' // fraction rendered as "41%"
  | 'pp' // difference of fractions rendered as "12 points"
  | 'integer' // "38,012"
  | 'number' // "1.7"
  | 'ratio' // "3.1×"
  | 'tau' // "0.58"
  | 'text'; // a string shown verbatim; a gate id is shown as its title from gates.json

export interface FindingValue {
  /** A number for numeric formats; a string (a name, a gate id) for `text`. */
  value: number | string;
  format: ValueFormat;
  ci?: CI;
}

/**
 * A key finding written by the pipeline. `headline` and `detail` are templates where
 * `{name}` is replaced with the formatted `values[name]`; the site never hard-codes numbers.
 */
export interface KeyFinding {
  id: string;
  headline: string;
  detail?: string;
  values: Record<string, FindingValue>;
}

export interface PairedContrast {
  metric: 'churn' | 'files_touched' | 'cc_delta';
  label: string;
  agent_median: number;
  gold_median: number;
  /** Wilcoxon signed-rank test p-value, agent vs gold on the same instance. */
  p_value: number;
  /** Effect size r = Z / sqrt(N). */
  effect_r: number;
}

export interface PolicyResult {
  policy: PolicyName;
  mrr: Estimate;
  ready_given_resolved: Estimate;
  kendall_tau: Estimate;
  /** Tasks the comparison was run on; set when the policies share a sample smaller than the study. */
  n_instances?: number;
}

export interface Summary {
  schema_version: '1.0';
  /** True for fixture data. The site shows a "preview data" ribbon when set. */
  synthetic: boolean;
  generated_at: ISODate;
  /** Policy the headline numbers are computed under. */
  policy: PolicyName;
  study: {
    n_submissions: number;
    n_instances: number;
    n_patches: number;
    n_repos: number;
    /** Release date of the earliest and latest submission. */
    date_first: ISODate;
    date_last: ISODate;
    bootstrap_resamples: number;
    /** e.g. 0.95 */
    ci_level: number;
    /** Gold failure rate above which a gate is flagged as poorly calibrated, e.g. 0.05. */
    gold_threshold: Rate;
  };
  headline: {
    /** Pooled over every (submission, instance) pair. */
    resolved_rate: Estimate;
    /** Merge-Ready Rate: P(resolved and verdict = ready), pooled. */
    mrr: Estimate;
    /** P(ready | resolved), pooled. */
    ready_given_resolved: Estimate;
    /** Share of the human-merged gold patches the gates call ready. */
    gold_ready_rate: Estimate;
    /** Kendall tau-b between the resolved ranking and the MRR ranking. */
    kendall_tau: Estimate;
    /** Number of submissions whose rank differs between the two rankings. */
    n_rank_changes: number;
    /** Median absolute rank shift. */
    median_abs_rank_shift: number;
  };
  top: {
    by_resolved: SubmissionRef;
    by_mrr: SubmissionRef;
    largest_rise: RankMove;
    largest_fall: RankMove;
  };
  trend: {
    /** Odds ratio of `ready` per year of release date, from the GLM on resolved patches. */
    odds_ratio_per_year: Estimate;
    p_value: number;
    /** Odds ratio for agent scaffolds relative to RAG baselines. */
    odds_ratio_agent_vs_rag: Estimate;
  };
  contrasts: PairedContrast[];
  policies: PolicyResult[];
  findings: KeyFinding[];
}

/* -------------------------------------------------------------- leaderboard.json */

export interface LeaderboardEntry {
  /** Stable id, the folder name in SWE-bench/experiments, e.g. "20240620_sweagent_claude3.5sonnet". */
  id: string;
  name: string;
  org: string;
  /** Release date of the submission. */
  date: ISODate;
  kind: SubmissionKind;
  open_weights: boolean;
  n_instances: number;
  n_resolved: number;
  /** Resolved patches whose verdict is ready. */
  n_ready_resolved: number;
  resolved: Rate;
  resolved_ci: CI;
  mrr: Rate;
  mrr_ci: CI;
  ready_given_resolved: Rate;
  ready_given_resolved_ci: CI;
  rank_resolved: number;
  rank_mrr: number;
  /** Verdict mix among resolved patches; sums to 1. */
  verdicts_resolved: Record<Verdict, Rate>;
  /** Share of resolved patches on which each gate warns or fails. */
  gate_fail_rates: Record<GateId, Rate>;
  /** Median 0–100 score of resolved patches. */
  median_score: number;
}

export interface LeaderboardFile {
  schema_version: '1.0';
  policy: PolicyName;
  submissions: LeaderboardEntry[];
}

/* -------------------------------------------------------------------- gates.json */

export interface GateInfo {
  id: GateId;
  title: string;
  kind: GateKind;
  /** One plain-language sentence a non-specialist can follow. */
  summary: string;
  /** The precise failure condition under the current policy. */
  fails_when: string;
  /** Why a maintainer would care. */
  rationale: string;
  /** Share of gold patches on which the gate warns or fails (its false-positive rate). */
  gold_fail_rate: Rate;
  gold_fail_ci: CI;
  gold_n: number;
  /** Share of resolved agent patches, pooled over submissions, on which the gate warns or fails. */
  agent_fail_rate: Rate;
}

export interface GatesFile {
  schema_version: '1.0';
  policy: PolicyName;
  gates: GateInfo[];
}

/* -------------------------------------------------------------------- repos.json */

export interface RepoEntry {
  /** "owner/name", e.g. "django/django". */
  repo: string;
  n_instances: number;
  n_patches: number;
  resolved: Rate;
  mrr: Rate;
  ready_given_resolved: Rate;
  ready_given_resolved_ci: CI;
  gold_ready_rate: Rate;
  gate_fail_rates: Record<GateId, Rate>;
}

export interface ReposFile {
  schema_version: '1.0';
  repos: RepoEntry[];
}

/* ------------------------------------------------------------ explorer/index.json */

export interface ExplorerIndexEntry {
  instance_id: string;
  repo: string;
  /** Short problem title, one line. */
  title: string;
  n_submissions: number;
  n_resolved: number;
  n_ready_resolved: number;
  gold_files: number;
  gold_changed_lines: number;
}

export interface ExplorerIndex {
  schema_version: '1.0';
  instances: ExplorerIndexEntry[];
}

/* ----------------------------------------------------- explorer/<instance_id>.json */

export interface PatchFinding {
  gate: GateId;
  severity: Severity;
  message: string;
  /** Repo-relative path, or null for patch-level findings. */
  path: string | null;
  /** Post-image line number, or null when the finding is not tied to a line. */
  line: number | null;
  /** Underlying tool rule (a ruff code, for example), if any. */
  rule: string | null;
}

export interface PatchReport {
  /** Unified diff (`git diff` format). */
  patch: string;
  verdict: Verdict;
  score: number;
  gates: Record<GateId, GateStatus>;
  findings: PatchFinding[];
}

export interface ExplorerSubmission extends PatchReport {
  /** Matches `LeaderboardEntry.id`. */
  submission: string;
  name: string;
  resolved: boolean;
}

export interface ExplorerInstance {
  schema_version: '1.0';
  instance_id: string;
  repo: string;
  title: string;
  /** First paragraph of the issue, plain text. */
  problem: string;
  base_commit: string;
  created_at: ISODate;
  gold: PatchReport;
  submissions: ExplorerSubmission[];
}
