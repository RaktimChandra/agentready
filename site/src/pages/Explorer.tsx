import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router-dom';

import { ResourceStatus } from '../components/Status';
import { VerdictBadge } from '../components/VerdictBadge';
import { useExplorerIndex, useInstance } from '../data/load';
import {
  GATE_IDS,
  type ExplorerIndexEntry,
  type ExplorerInstance,
  type ExplorerSubmission,
  type GateStatus,
} from '../data/types';
import { findingAnchor } from '../explorer/anchors';
import { DiffView, type IndexedFinding } from '../explorer/DiffView';
import { formatDate } from '../lib/format';
import { plural } from '../lib/words';
import './Explorer.css';

type View = 'split' | 'stacked';
const VIEW_KEY = 'agentready-diff-view';

/** The most instructive default: the task with the most resolved-but-not-ready patches. */
function defaultInstance(list: ExplorerIndexEntry[]): string | undefined {
  return [...list].sort(
    (a, b) =>
      b.n_resolved - b.n_ready_resolved - (a.n_resolved - a.n_ready_resolved) ||
      a.instance_id.localeCompare(b.instance_id),
  )[0]?.instance_id;
}

/** Prefer a resolved patch that is not ready: the case the site is about. */
function defaultSubmission(inst: ExplorerInstance): string | undefined {
  const subs = inst.submissions;
  return (
    subs.find((s) => s.resolved && s.verdict !== 'ready' && s.findings.length > 1) ??
    subs.find((s) => s.resolved && s.verdict !== 'ready') ??
    subs[0]
  )?.submission;
}

function initialView(): View {
  try {
    const v = localStorage.getItem(VIEW_KEY);
    if (v === 'split' || v === 'stacked') return v;
  } catch {
    /* ignore */
  }
  return typeof window !== 'undefined' && window.innerWidth >= 1200 ? 'split' : 'stacked';
}

export default function Explorer() {
  const { instanceId, submissionId } = useParams();
  const index = useExplorerIndex();

  if (index.status !== 'ready') {
    return (
      <div className="wrap">
        <ResourceStatus resource={index} label="explorer index" />
      </div>
    );
  }
  const list = index.data.instances;
  if (!instanceId || !list.some((i) => i.instance_id === instanceId)) {
    const first = defaultInstance(list);
    if (!first) return <p className="wrap status">The explorer has no tasks yet.</p>;
    return <Navigate to={`/explorer/${first}`} replace />;
  }
  return <ExplorerBody list={list} instanceId={instanceId} submissionId={submissionId} />;
}

function ExplorerBody({
  list,
  instanceId,
  submissionId,
}: {
  list: ExplorerIndexEntry[];
  instanceId: string;
  submissionId: string | undefined;
}) {
  const navigate = useNavigate();
  const inst = useInstance(instanceId);
  const meta = list.find((i) => i.instance_id === instanceId);
  const byRepo = useMemo(() => {
    const m = new Map<string, ExplorerIndexEntry[]>();
    for (const i of list) m.set(i.repo, [...(m.get(i.repo) ?? []), i]);
    return [...m.entries()];
  }, [list]);

  return (
    <>
      <header className="wrap ex-head">
        <span className="kicker">Explorer</span>
        <div className="ex-pick">
          <label className="control-label" htmlFor="task-select">
            Task ({list.length} in this sample)
          </label>
          <select
            id="task-select"
            className="select"
            value={instanceId}
            onChange={(e) => navigate(`/explorer/${e.target.value}`)}
          >
            {byRepo.map(([repo, items]) => (
              <optgroup key={repo} label={repo}>
                {items.map((i) => (
                  <option key={i.instance_id} value={i.instance_id}>
                    {i.instance_id}: {i.title}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </div>
        <h1 className="ex-title">{meta?.title ?? instanceId}</h1>
        {inst.status === 'ready' && (
          <>
            <p className="ex-meta note">
              <code>{inst.data.repo}</code> · <code>{inst.data.instance_id}</code> · opened{' '}
              {formatDate(inst.data.created_at, { day: true })} · base{' '}
              <code>{inst.data.base_commit.slice(0, 10)}</code>
            </p>
            <p className="ex-problem">{inst.data.problem}</p>
          </>
        )}
      </header>
      {inst.status !== 'ready' ? (
        <div className="wrap">
          <ResourceStatus resource={inst} label="patches for this task" />
        </div>
      ) : (
        <InstanceView inst={inst.data} submissionId={submissionId} />
      )}
    </>
  );
}

function InstanceView({
  inst,
  submissionId,
}: {
  inst: ExplorerInstance;
  submissionId: string | undefined;
}) {
  const navigate = useNavigate();
  const [view, setView] = useState<View>(initialView);
  const [activeFinding, setActiveFinding] = useState<number | null>(null);
  const listRef = useRef<HTMLOListElement>(null);

  const subs = inst.submissions;
  const selected = subs.find((s) => s.submission === submissionId);
  const fallback = defaultSubmission(inst);

  const go = useCallback(
    (id: string, focus = false) => {
      setActiveFinding(null);
      navigate(`/explorer/${inst.instance_id}/${id}`, { replace: true });
      if (focus) {
        requestAnimationFrame(() =>
          listRef.current
            ?.querySelector<HTMLButtonElement>(`[data-id="${CSS.escape(id)}"]`)
            ?.focus(),
        );
      }
    },
    [inst.instance_id, navigate],
  );

  const step = useCallback(
    (dir: 1 | -1, focus = false) => {
      const i = subs.findIndex((s) => s.submission === selected?.submission);
      const next = subs[Math.min(subs.length - 1, Math.max(0, i + dir))];
      if (next) go(next.submission, focus);
    },
    [subs, selected, go],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'SELECT' || t.tagName === 'TEXTAREA'))
        return;
      const inList = !!t && !!listRef.current?.contains(t);
      if (e.key === 'j' || e.key === ']' || (inList && e.key === 'ArrowDown')) {
        e.preventDefault();
        step(1, inList);
      } else if (e.key === 'k' || e.key === '[' || (inList && e.key === 'ArrowUp')) {
        e.preventDefault();
        step(-1, inList);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [step]);

  if (!selected) {
    return fallback ? <Navigate to={`/explorer/${inst.instance_id}/${fallback}`} replace /> : null;
  }

  const findings: IndexedFinding[] = selected.findings.map((f, index) => ({ ...f, index }));
  const position = subs.indexOf(selected) + 1;
  const resolvedCount = subs.filter((s) => s.resolved).length;

  const showFinding = (i: number) => {
    setActiveFinding(i);
    const el = document.getElementById(findingAnchor('agent', i));
    if (el) {
      el.scrollIntoView({
        block: 'center',
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
      });
      el.focus({ preventScroll: true });
    }
  };

  const setAndStoreView = (v: View) => {
    setView(v);
    try {
      localStorage.setItem(VIEW_KEY, v);
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="wrap ex-grid">
      <aside className="ex-side" aria-label="Patches and findings">
        <div className="ex-side__block">
          <div className="ex-side__head">
            <h2 className="ex-side__title">
              {subs.length} agent {plural(subs.length, 'patch', 'patches')}
            </h2>
            <span className="note">{resolvedCount} resolved</span>
          </div>
          <ol className="ex-list" ref={listRef}>
            {subs.map((s) => (
              <li key={s.submission}>
                <button
                  type="button"
                  data-id={s.submission}
                  className={`ex-item${s.submission === selected.submission ? ' is-current' : ''}`}
                  aria-current={s.submission === selected.submission ? 'true' : undefined}
                  onClick={() => go(s.submission)}
                >
                  <span className="ex-item__name">{s.name}</span>
                  <span className="ex-item__meta">
                    <span className={`ex-res${s.resolved ? ' ex-res--yes' : ''}`}>
                      {s.resolved ? 'Resolved' : 'Not resolved'}
                    </span>
                    <VerdictBadge verdict={s.verdict} small />
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <p className="ex-keys note">
            <kbd>j</kbd> <kbd>k</kbd> or <kbd>[</kbd> <kbd>]</kbd> step through patches
          </p>
        </div>

        <section className="ex-side__block ex-findings" aria-labelledby="findings-h">
          <div className="ex-side__head">
            <h2 id="findings-h" className="ex-side__title">
              Findings
            </h2>
            <span className="note">{findings.length === 0 ? 'none' : findings.length}</span>
          </div>
          {findings.length === 0 ? (
            <p className="note">
              Every gate passes. A maintainer could merge this patch as written.
            </p>
          ) : (
            <ol className="ex-flist">
              {findings.map((f) => (
                <li key={f.index}>
                  <button
                    type="button"
                    className={`ex-f ex-f--${f.severity}${activeFinding === f.index ? ' is-active' : ''}`}
                    onClick={() => showFinding(f.index)}
                  >
                    <span className="ex-f__top">
                      <code>{f.gate}</code>
                      <span className="ex-f__sev">
                        {f.severity === 'block'
                          ? 'blocks'
                          : f.severity === 'warn'
                            ? 'review'
                            : 'note'}
                      </span>
                    </span>
                    <span className="ex-f__msg">{f.message}</span>
                    {f.path && (
                      <code className="ex-f__loc">
                        {f.path}
                        {f.line !== null ? `:${f.line}` : ''}
                      </code>
                    )}
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>
      </aside>

      <div className="ex-main">
        <div className="ex-bar">
          <div className="ex-bar__who">
            <span className="note num">
              Patch {position} of {subs.length}
            </span>
            <h2 className="ex-bar__name">{selected.name}</h2>
            <div className="ex-bar__facts">
              <VerdictBadge verdict={selected.verdict} score={selected.score} />
              <span className={`ex-res ex-res--big${selected.resolved ? ' ex-res--yes' : ''}`}>
                {selected.resolved ? 'Resolves the task' : 'Does not resolve the task'}
              </span>
            </div>
          </div>
          <GateStrip gates={selected.gates} />
          <div className="ex-bar__view">
            <span className="control-label" id="view-l">
              Layout
            </span>
            <div className="seg" role="group" aria-labelledby="view-l">
              <button
                type="button"
                aria-pressed={view === 'split'}
                onClick={() => setAndStoreView('split')}
              >
                Side by side
              </button>
              <button
                type="button"
                aria-pressed={view === 'stacked'}
                onClick={() => setAndStoreView('stacked')}
              >
                Stacked
              </button>
            </div>
          </div>
        </div>

        <div className={`ex-diffs ex-diffs--${view}`}>
          <DiffView
            title="Agent patch"
            subtitle={selected.name}
            patch={selected.patch}
            findings={findings}
            anchor="agent"
            activeFinding={activeFinding}
          />
          <DiffView
            title="Gold patch"
            subtitle="merged by the maintainers"
            patch={inst.gold.patch}
            anchor="gold"
          />
        </div>
      </div>
    </div>
  );
}

const STATUS_WORD: Record<GateStatus, string> = {
  pass: 'passes',
  warn: 'warns',
  fail: 'fails',
  skip: 'skipped',
};

/** Twelve cells, one per gate, in catalogue order; failing gates are named in text too. */
function GateStrip({ gates }: { gates: ExplorerSubmission['gates'] }) {
  const failing = GATE_IDS.filter((g) => gates[g] === 'fail' || gates[g] === 'warn');
  return (
    <div className="gstrip">
      <span className="control-label">Gates</span>
      <ol className="gstrip__cells" aria-label="Gate results">
        {GATE_IDS.map((g) => {
          const st = gates[g] ?? 'skip';
          return (
            <li
              key={g}
              className={`gstrip__cell gstrip__cell--${st}`}
              title={`${g} ${STATUS_WORD[st]}`}
            >
              <span className="visually-hidden">
                {g} {STATUS_WORD[st]}
              </span>
            </li>
          );
        })}
      </ol>
      <span className="gstrip__text note">
        {failing.length === 0 ? 'All pass' : `${failing.length} of ${GATE_IDS.length} fire`}
      </span>
    </div>
  );
}
