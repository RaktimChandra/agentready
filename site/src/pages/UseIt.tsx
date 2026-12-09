import { CodeBlock } from '../components/CodeBlock';
import { VerdictBadge } from '../components/VerdictBadge';
import './UseIt.css';

/** Where the GitHub Action is published. Change here if the repository moves. */
const ACTION_REF = 'RaktimChandra/agentready/action@main';

const INSTALL = `# Python 3.11 or newer
pipx install git+https://github.com/RaktimChandra/agentready
# or: pip install "git+https://github.com/RaktimChandra/agentready"
agentready gates               # list the twelve gates and what they check`;

const USAGE = `# Check the working tree against main
git diff origin/main... > change.diff
agentready check change.diff --repo . --base origin/main

# Compare with a reference patch (the study uses the gold patch)
agentready check agent.diff --reference human.diff --policy strict

# Machine-readable output for CI and code scanning
agentready check change.diff --format json --output report.json
agentready check change.diff --format sarif --output agentready.sarif

# Fail the job on review as well as block
agentready check change.diff --fail-on review`;

const ACTION = `# .github/workflows/agentready.yml
name: AgentReady

on:
  pull_request:
    types: [opened, synchronize, reopened]

permissions:
  contents: read
  pull-requests: write     # to post the summary comment
  security-events: write   # to upload SARIF findings

jobs:
  merge-gates:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: ${ACTION_REF}
        with:
          policy: default      # lenient | default | strict | file.toml
          fail-on: block       # block | review
          comment: true        # post or update one summary comment
          sarif: true          # annotate findings in the diff view`;

const EXIT_CODES: [string, string][] = [
  ['0', 'Ready: every gate passes.'],
  ['1', 'Review: a soft gate warns. Only with --fail-on review; otherwise 0.'],
  ['2', 'Block: a hard gate fails.'],
  ['3', 'Usage or internal error.'],
];

const INPUTS: [string, string, string][] = [
  ['policy', 'default', 'Named policy or a TOML file with your own thresholds.'],
  ['fail-on', 'block', 'Verdict that fails the check: block, or review for stricter repositories.'],
  ['comment', 'true', 'Post one summary comment and update it on every push.'],
  ['sarif', 'true', 'Upload findings so they appear on the changed lines.'],
  ['base', 'PR base', 'Revision the patch is compared against.'],
];

/** Example PR comment, matching the Markdown report format. Illustrative, not study data. */
const SAMPLE_GATES: { id: string; title: string; status: 'pass' | 'warn' | 'fail' }[] = [
  { id: 'AR-APPLY', title: 'Applies cleanly', status: 'pass' },
  { id: 'AR-SYNTAX', title: 'Parses', status: 'pass' },
  { id: 'AR-SCRATCH', title: 'No scratch files', status: 'fail' },
  { id: 'AR-TESTS', title: 'Leaves tests alone', status: 'pass' },
  { id: 'AR-DEBUG', title: 'No debug output', status: 'pass' },
  { id: 'AR-LINT', title: 'No new correctness lint', status: 'pass' },
  { id: 'AR-SECURITY', title: 'No new security smells', status: 'pass' },
  { id: 'AR-COMPLEXITY', title: 'Proportionate complexity', status: 'pass' },
  { id: 'AR-SCOPE', title: 'Stays in scope', status: 'warn' },
  { id: 'AR-CHURN', title: 'Proportionate size', status: 'pass' },
  { id: 'AR-STYLE', title: 'Clean style', status: 'warn' },
  { id: 'AR-API', title: 'Stable public API', status: 'pass' },
];

const STATUS_TEXT = { pass: 'pass', warn: 'warn', fail: 'fail' } as const;

export default function UseIt() {
  return (
    <>
      <header className="wrap page-head">
        <span className="kicker">Use it</span>
        <h1>Run the same gates on your own pull requests</h1>
        <p className="lede">
          The engine behind the study is a command-line tool and a GitHub Action. It reads a diff,
          runs the gates against the files it touches, and returns a verdict a reviewer can act on
          before reading a line.
        </p>
      </header>

      <div className="wrap useit">
        <section className="useit__col" aria-labelledby="cli-h">
          <h2 id="cli-h">Command line</h2>
          <CodeBlock label="Install" lang="shell" code={INSTALL} />
          <CodeBlock label="Check a change" lang="shell" code={USAGE} />
          <h3>Exit codes</h3>
          <table className="datatable useit__table">
            <caption className="visually-hidden">Exit codes of agentready check</caption>
            <thead>
              <tr>
                <th scope="col">Code</th>
                <th scope="col">Meaning</th>
              </tr>
            </thead>
            <tbody>
              {EXIT_CODES.map(([code, meaning]) => (
                <tr key={code}>
                  <td className="num">
                    <code>{code}</code>
                  </td>
                  <td>{meaning}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="note">
            Without a reference patch, the relative gates (scope, size, complexity, API) fall back
            to absolute thresholds from the policy.
          </p>
        </section>

        <section className="useit__col" aria-labelledby="action-h">
          <h2 id="action-h">GitHub Action</h2>
          <CodeBlock label="Workflow" lang="yaml" code={ACTION} />
          <h3>Inputs</h3>
          <table className="datatable useit__table">
            <caption className="visually-hidden">Inputs of the GitHub Action</caption>
            <thead>
              <tr>
                <th scope="col">Input</th>
                <th scope="col">Default</th>
                <th scope="col">What it does</th>
              </tr>
            </thead>
            <tbody>
              {INPUTS.map(([name, def, what]) => (
                <tr key={name}>
                  <td>
                    <code>{name}</code>
                  </td>
                  <td>
                    <code>{def}</code>
                  </td>
                  <td>{what}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>

      <section className="wrap section" aria-labelledby="comment-h">
        <div className="section-head">
          <span className="kicker">What reviewers see</span>
          <h2 id="comment-h">The pull-request comment</h2>
          <p>
            One comment per pull request, updated on each push. The verdict and score come first,
            then every gate, then the findings a reviewer should look at, each with its file and
            line. This example is illustrative.
          </p>
        </div>

        <article className="prc" aria-label="Example pull request comment">
          <header className="prc__head">
            <span className="prc__avatar" aria-hidden="true">
              AR
            </span>
            <span className="prc__who">agentready</span>
            <span className="prc__tag">bot</span>
            <span className="prc__when">commented on this pull request</span>
          </header>
          <div className="prc__body">
            <p className="prc__verdict">
              <VerdictBadge verdict="block" score={42} />
              <span>
                Not ready to merge: <strong>1 hard gate fails</strong>, 2 soft gates warn.
              </span>
            </p>
            <table className="prc__gates">
              <caption className="visually-hidden">Gate results</caption>
              <thead>
                <tr>
                  <th scope="col">Gate</th>
                  <th scope="col">Check</th>
                  <th scope="col">Result</th>
                </tr>
              </thead>
              <tbody>
                {SAMPLE_GATES.map((g) => (
                  <tr key={g.id} className={`prc__g prc__g--${g.status}`}>
                    <td>
                      <code>{g.id}</code>
                    </td>
                    <td>{g.title}</td>
                    <td>
                      <span className="prc__status">{STATUS_TEXT[g.status]}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3 className="prc__h">Findings</h3>
            <ol className="prc__findings">
              <li>
                <strong className="prc__sev prc__sev--block">block</strong> <code>AR-SCRATCH</code>{' '}
                Adds the scratch file <code>reproduce_issue.py</code> at the repository root.{' '}
                <code className="prc__loc">reproduce_issue.py:1</code>
              </li>
              <li>
                <strong className="prc__sev prc__sev--warn">warn</strong> <code>AR-SCOPE</code>{' '}
                Touches <code>src/pkg/_compat.py</code>, which the reference patch leaves alone.{' '}
                <code className="prc__loc">src/pkg/_compat.py:15</code>
              </li>
              <li>
                <strong className="prc__sev prc__sev--warn">warn</strong> <code>AR-STYLE</code> Adds
                a TODO marker (FIX002). <code className="prc__loc">src/pkg/dates.py:18</code>
              </li>
            </ol>
            <p className="prc__foot">
              Policy <code>default</code> · 12 gates · full report in the job summary and the
              code-scanning tab
            </p>
          </div>
        </article>
      </section>
    </>
  );
}
