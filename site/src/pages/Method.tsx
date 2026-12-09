import { ResourceStatus } from '../components/Status';
import { all, useGates, useSummary } from '../data/load';
import {
  formatCI,
  formatDate,
  formatInteger,
  formatNumber,
  formatP,
  formatPercent,
  formatValue,
} from '../lib/format';
import { numberWord } from '../lib/words';
import './Method.css';

const SECTIONS = [
  'Data',
  'Rebuilding the tasks',
  'Gates and verdicts',
  'Calibration on gold',
  'Statistics',
  'Sensitivity',
  'Threats to validity',
];

function jump(n: number) {
  const el = document.getElementById(`m-${n}`);
  if (!el) return;
  const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  el.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' });
  el.focus({ preventScroll: true });
}

export default function Method() {
  const res = all(useSummary(), useGates());
  if (res.status !== 'ready') {
    return (
      <div className="wrap">
        <ResourceStatus resource={res} label="method data" />
      </div>
    );
  }
  const [s, gatesFile] = res.data;
  const { study, headline, trend } = s;
  const gates = gatesFile.gates;
  const nHard = gates.filter((g) => g.kind === 'hard').length;
  const flagged = gates.filter((g) => g.gold_fail_rate > study.gold_threshold);
  const ciPct = Math.round(study.ci_level * 100);
  const orYear = trend.odds_ratio_per_year;
  const orAgent = trend.odds_ratio_agent_vs_rag;

  return (
    <>
      <header className="wrap page-head">
        <span className="kicker">Method</span>
        <h1>How the audit was done, and where it could be wrong</h1>
        <p className="lede">
          Everything here is reproducible from public data. The gates are deterministic, so the same
          patch always gets the same verdict; the statistics are resampled so every number comes
          with its uncertainty.
        </p>
      </header>

      <div className="wrap method">
        <nav className="method__toc" aria-label="On this page">
          <ol>
            {SECTIONS.map((label, i) => (
              <li key={label}>
                <button type="button" className="textbutton" onClick={() => jump(i + 1)}>
                  {label}
                </button>
              </li>
            ))}
          </ol>
        </nav>

        <article className="prose method__body">
          <h2 id="m-1" tabIndex={-1}>
            1. Data
          </h2>
          <p>
            The patches are the predictions that {study.n_submissions} submissions to SWE-bench
            Verified published in the public <code>SWE-bench/experiments</code> repository, released
            between {formatDate(study.date_first)} and {formatDate(study.date_last)}. Some
            prediction files were later moved out of the repository; we recovered them from its git
            history. Each submission&rsquo;s list of resolved tasks comes from its published results
            file, so &ldquo;resolved&rdquo; here means exactly what it means on the leaderboard.
          </p>
          <ol className="steps" aria-label="Pipeline">
            <li>
              <strong>Corpus</strong>
              <span>
                {formatInteger(study.n_patches)} patches and resolved labels from{' '}
                {study.n_submissions} submissions.
              </span>
            </li>
            <li>
              <strong>Tasks</strong>
              <span>
                {study.n_instances} tasks from {study.n_repos} repositories, rebuilt from upstream
                history.
              </span>
            </li>
            <li>
              <strong>Gates</strong>
              <span>
                {capitalise(numberWord(gates.length))} gates run on every patch and on every gold
                patch.
              </span>
            </li>
            <li>
              <strong>Statistics</strong>
              <span>Bootstrap intervals, rank agreement, regression, paired tests.</span>
            </li>
            <li>
              <strong>Export</strong>
              <span>The JSON files this site reads.</span>
            </li>
          </ol>

          <h2 id="m-2" tabIndex={-1}>
            2. Rebuilding the tasks
          </h2>
          <p>
            To compare an agent&rsquo;s patch with the human fix we need the code both started from
            and the change the maintainers accepted. For each task we fetch the pull request&rsquo;s
            head (<code>refs/pull/N/head</code>) from the upstream repository, find its merge base
            with the default branch, and take <code>git diff merge_base..pr_head</code>. Changes to
            non-test paths form the gold patch; changes to test paths form the test patch.
          </p>
          <p>
            Every rebuilt task is checked against the agents&rsquo; own patches: the pre-image blob
            hashes on their <code>index</code> lines must exist at our base commit. A task that
            fails the check is rebuilt by hand or dropped, never guessed.
          </p>

          <h2 id="m-3" tabIndex={-1}>
            3. Gates and verdicts
          </h2>
          <p>
            A gate is a pure function of the patch, the files it touches and, when available, the
            gold patch for the same task. It returns pass, warn, fail or skip, plus the measurements
            behind the result. Tool findings are matched between the code before and after the patch
            by rule and by the normalised text of the line, not by line number, so code that merely
            moves is not counted as new.
          </p>
          <p>
            {capitalise(numberWord(nHard))} gates are <em>hard</em>: if any fails, the verdict is{' '}
            <strong>block</strong>. The other {numberWord(gates.length - nHard)} are <em>soft</em>:
            a warning makes the verdict <strong>review</strong>. A patch on which every gate passes
            is <strong>ready</strong>. A 0&ndash;100 score subtracts a fixed penalty per failing
            gate, for ordering patches within a verdict.
          </p>
          <p
            className="formula"
            aria-label="Merge-Ready Rate equals the probability that a patch is resolved and ready"
          >
            <span>Merge-Ready Rate</span> = <i>P</i>(resolved <span aria-hidden="true">∧</span>
            <span className="visually-hidden">and</span> ready)
          </p>

          <h2 id="m-4" tabIndex={-1}>
            4. Calibration on gold
          </h2>
          <p>
            Before any agent patch was scored, every gate ran on the {study.n_instances} gold
            patches, in its reference-free mode. A gate that fires on human work that was merged is
            measuring taste, not a defect. The gold patches pass every gate{' '}
            {formatPercent(headline.gold_ready_rate.value)} of the time ({ciPct}% CI{' '}
            {formatCI(headline.gold_ready_rate.ci)}).
          </p>
          <p>
            We fixed a budget in advance: a gate may fire on at most{' '}
            {formatPercent(study.gold_threshold)} of gold patches.{' '}
            {flagged.length === 0
              ? 'Every gate is within it.'
              : `${capitalise(numberWord(flagged.length))} ${flagged.length === 1 ? 'gate exceeds' : 'gates exceed'} it (${flagged
                  .map((g) => `${g.id} at ${formatPercent(g.gold_fail_rate)}`)
                  .join(
                    ', ',
                  )}). They are reported and flagged rather than loosened, because tuning thresholds on the agent results would let the result choose the method.`}
          </p>

          <h2 id="m-5" tabIndex={-1}>
            5. Statistics
          </h2>
          <h3>Intervals</h3>
          <p>
            All intervals are {ciPct}% percentile bootstrap intervals from{' '}
            {formatInteger(study.bootstrap_resamples)} resamples of tasks. Resampling is paired:
            each resample draws one set of tasks and recomputes every submission on it, so
            comparisons between submissions keep their shared task difficulty.
          </p>
          <h3>Rank agreement</h3>
          <p>
            Agreement between the ranking by % resolved and the ranking by Merge-Ready Rate is
            measured with Kendall&rsquo;s τ<sub>b</sub>, which handles ties. Across all submissions
            τ = <strong className="num">{formatValue(headline.kendall_tau.value, 'tau')}</strong> (
            {ciPct}% CI {formatCI(headline.kendall_tau.ci, 'tau')}); {headline.n_rank_changes} of{' '}
            {study.n_submissions} submissions change rank and the median move is{' '}
            {headline.median_abs_rank_shift} places.
          </p>
          <h3>Trend</h3>
          <p>
            A logistic regression on resolved patches models{' '}
            <code>ready ~ release date + kind + repository</code> with standard errors clustered by
            task. Each year of release date multiplies the odds that a resolved patch is ready by{' '}
            <strong className="num">{formatNumber(orYear.value, 2)}</strong> ({ciPct}% CI{' '}
            {formatNumber(orYear.ci[0], 2)}&ndash;{formatNumber(orYear.ci[1], 2)},{' '}
            {formatP(trend.p_value)}).
            {orYear.ci[1] < 1
              ? ' Resolved patches from newer submissions are less often ready.'
              : orYear.ci[0] > 1
                ? ' Resolved patches from newer submissions are more often ready.'
                : ' The data do not show a clear change over time.'}{' '}
            Agent scaffolds against retrieval baselines: odds ratio {formatNumber(orAgent.value, 2)}{' '}
            ({ciPct}% CI {formatNumber(orAgent.ci[0], 2)}&ndash;{formatNumber(orAgent.ci[1], 2)}).
          </p>
          <h3>Agent against gold, task by task</h3>
          <p>
            For each resolved patch we compare its size and shape with the gold patch for the same
            task, using the Wilcoxon signed-rank test and its effect size r.
          </p>
          <div className="scroll-x">
            <table className="datatable method__table">
              <caption className="visually-hidden">Paired agent against gold contrasts</caption>
              <thead>
                <tr>
                  <th scope="col">Measure</th>
                  <th scope="col" className="r">
                    Agent median
                  </th>
                  <th scope="col" className="r">
                    Gold median
                  </th>
                  <th scope="col" className="r">
                    Effect r
                  </th>
                  <th scope="col" className="r">
                    p
                  </th>
                </tr>
              </thead>
              <tbody>
                {s.contrasts.map((c) => (
                  <tr key={c.metric}>
                    <th scope="row">{c.label}</th>
                    <td className="r num">{formatNumber(c.agent_median, 1)}</td>
                    <td className="r num">{formatNumber(c.gold_median, 1)}</td>
                    <td className="r num">{formatNumber(c.effect_r, 2)}</td>
                    <td className="r num">{formatP(c.p_value).replace(/^p /, '')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2 id="m-6" tabIndex={-1}>
            6. Sensitivity to the policy
          </h2>
          <p>
            Thresholds are a choice. We repeated the analysis under a lenient and a strict policy.
            The level of the Merge-Ready Rate moves with the policy, as it must; the question is
            whether the conclusion survives.
            {s.policies[0]?.n_instances !== undefined &&
              s.policies[0].n_instances < s.study.n_instances && (
                <>
                  {' '}
                  All three policies are scored on the same seeded random sample of{' '}
                  {formatValue(s.policies[0].n_instances, 'integer')} tasks, so the rows compare
                  like with like; the headline numbers elsewhere use all{' '}
                  {formatValue(s.study.n_instances, 'integer')}.
                </>
              )}
          </p>
          <div className="scroll-x">
            <table className="datatable method__table">
              <caption className="visually-hidden">Headline results under three policies</caption>
              <thead>
                <tr>
                  <th scope="col">Policy</th>
                  <th scope="col" className="r">
                    Merge-Ready Rate
                  </th>
                  <th scope="col" className="r">
                    Ready if resolved
                  </th>
                  <th scope="col" className="r">
                    Kendall τ
                  </th>
                </tr>
              </thead>
              <tbody>
                {s.policies.map((p) => (
                  <tr key={p.policy} className={p.policy === s.policy ? 'is-current' : undefined}>
                    <th scope="row">
                      {capitalise(p.policy)}
                      {p.policy === s.policy && <span className="tag">headline</span>}
                    </th>
                    <td className="r num">
                      {formatPercent(p.mrr.value)}{' '}
                      <span className="muted">({formatCI(p.mrr.ci)})</span>
                    </td>
                    <td className="r num">
                      {formatPercent(p.ready_given_resolved.value)}{' '}
                      <span className="muted">({formatCI(p.ready_given_resolved.ci)})</span>
                    </td>
                    <td className="r num">
                      {formatValue(p.kendall_tau.value, 'tau')}{' '}
                      <span className="muted">({formatCI(p.kendall_tau.ci, 'tau')})</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h2 id="m-7" tabIndex={-1}>
            7. Threats to validity
          </h2>
          <ul>
            <li>
              <strong>Gates are proxies for review.</strong> They catch defects a reviewer would
              object to; they cannot see design quality, naming or whether the fix is the right one.
              A ready verdict means &ldquo;nothing a mechanical check objects to&rdquo;, not
              &ldquo;approved&rdquo;.
            </li>
            <li>
              <strong>The gold patch is one acceptable fix, not the only one.</strong> Relative
              gates (scope, size, complexity, API) penalise departures from it. A different but
              better fix can be sent to review.
            </li>
            <li>
              <strong>Rebuilt history may differ from what was merged.</strong> Pull-request heads
              can differ from the squashed commit maintainers merged. The blob-hash check catches
              mismatched starting points, not later edits by maintainers.
            </li>
            <li>
              <strong>Submissions differ in more than their model.</strong> Scaffolds, prompts, cost
              limits and post-processing vary, and some strip scratch files before submitting.
              Results describe what was submitted, not what a system could do with more care.
            </li>
            <li>
              <strong>Time and model are confounded.</strong> Later submissions use newer models and
              newer scaffolds; the trend estimate cannot separate them.
            </li>
            <li>
              <strong>SWE-bench Verified is Python and skews to a few projects.</strong> Django
              alone supplies a large share of the tasks. Findings may not transfer to other
              languages or codebases.
            </li>
            <li>
              <strong>Tool versions matter.</strong> Lint and security gates depend on the ruff
              version and rule set; both are pinned and recorded with the export.
            </li>
          </ul>
          {s.synthetic && (
            <p className="method__synthetic note">
              The numbers on this page come from synthetic preview fixtures with the same shape as
              the study export. The method is as described; the results are placeholders.
            </p>
          )}
        </article>
      </div>
    </>
  );
}

function capitalise(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
