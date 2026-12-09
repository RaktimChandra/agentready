import { Fragment, useMemo } from 'react';

import type { PatchFinding, Severity } from '../data/types';
import { diffStats, parseUnifiedDiff, type DiffLine, type FileDiff } from '../lib/diff';
import { highlightLine, INITIAL_STATE, type HighlightState, type Token } from '../lib/highlight';
import { findingAnchor } from './anchors';
import './DiffView.css';

const SEVERITY_LABEL: Record<Severity, string> = { block: 'Blocks', warn: 'Review', info: 'Note' };

export interface IndexedFinding extends PatchFinding {
  /** Position in the patch's finding list; used for in-page anchors. */
  index: number;
}

interface Props {
  title: string;
  subtitle?: string;
  patch: string;
  findings?: IndexedFinding[];
  /** Prefix for finding anchor ids, e.g. "agent". */
  anchor?: string;
  activeFinding?: number | null;
}

interface RenderedLine extends DiffLine {
  tokens: Token[];
}

function highlightFile(file: FileDiff) {
  const isPython = file.path.endsWith('.py');
  return file.hunks.map((h) => {
    // Separate pre- and post-image states so a docstring opened on a deleted line
    // does not colour the added lines that replace it.
    let oldState: HighlightState = INITIAL_STATE;
    let newState: HighlightState = INITIAL_STATE;
    const lines: RenderedLine[] = h.lines.map((l) => {
      if (!isPython) return { ...l, tokens: [{ type: 'plain', text: l.text }] };
      const r = highlightLine(l.text, l.kind === 'del' ? oldState : newState);
      if (l.kind === 'del') oldState = r.state;
      else if (l.kind === 'add') newState = r.state;
      else {
        oldState = r.state;
        newState = r.state;
      }
      return { ...l, tokens: r.tokens };
    });
    return { hunk: h, lines };
  });
}

function FindingNote({
  f,
  anchor,
  active,
}: {
  f: IndexedFinding;
  anchor: string;
  active: boolean;
}) {
  return (
    <div
      id={findingAnchor(anchor, f.index)}
      className={`fnote fnote--${f.severity}${active ? ' is-active' : ''}`}
      tabIndex={-1}
    >
      <span className="fnote__sev">{SEVERITY_LABEL[f.severity]}</span>
      <code className="fnote__gate">{f.gate}</code>
      <span className="fnote__msg">{f.message}</span>
      {f.rule && <code className="fnote__rule">{f.rule}</code>}
    </div>
  );
}

const STATUS_LABEL: Record<FileDiff['status'], string> = {
  modified: 'modified',
  added: 'new file',
  deleted: 'deleted',
  renamed: 'renamed',
};

export function DiffView({
  title,
  subtitle,
  patch,
  findings = [],
  anchor = 'diff',
  activeFinding = null,
}: Props) {
  const files = useMemo(() => parseUnifiedDiff(patch), [patch]);
  const rendered = useMemo(() => files.map((f) => ({ file: f, hunks: highlightFile(f) })), [files]);
  const stats = diffStats(files);

  const patchLevel = findings.filter(
    (f) => f.path === null || !files.some((file) => file.path === f.path),
  );

  return (
    <section className="diff" aria-label={title}>
      <header className="diff__head">
        <h3 className="diff__title">{title}</h3>
        {subtitle && <span className="diff__subtitle">{subtitle}</span>}
        <span className="diff__stats num">
          {stats.files} {stats.files === 1 ? 'file' : 'files'}
          <span className="diff__plus"> +{stats.added}</span>
          <span className="diff__minus"> −{stats.removed}</span>
        </span>
      </header>

      {patchLevel.length > 0 && (
        <div className="diff__patchnotes">
          {patchLevel.map((f) => (
            <FindingNote key={f.index} f={f} anchor={anchor} active={activeFinding === f.index} />
          ))}
        </div>
      )}

      {files.length === 0 && <p className="diff__empty note">This submission produced no patch.</p>}

      {rendered.map(({ file, hunks }) => {
        const fileFindings = findings.filter((f) => f.path === file.path);
        const placed = new Set<number>();
        const byLine = new Map<number, IndexedFinding[]>();
        for (const h of hunks) {
          for (const l of h.lines) {
            if (l.newNo === null) continue;
            const here = fileFindings.filter((f) => f.line === l.newNo && !placed.has(f.index));
            if (here.length) {
              here.forEach((f) => placed.add(f.index));
              byLine.set(l.newNo, here);
            }
          }
        }
        const unplaced = fileFindings.filter((f) => !placed.has(f.index));

        return (
          <div className="diff__file" key={file.path}>
            <div className="diff__path">
              <span className={`diff__status diff__status--${file.status}`}>
                {STATUS_LABEL[file.status]}
              </span>
              <code>{file.path}</code>
              <span className="diff__filestats num">
                <span className="diff__plus">+{file.added}</span>{' '}
                <span className="diff__minus">−{file.removed}</span>
              </span>
            </div>
            {unplaced.map((f) => (
              <FindingNote key={f.index} f={f} anchor={anchor} active={activeFinding === f.index} />
            ))}
            <table className="diff__table">
              <colgroup>
                <col className="diff__col-no" />
                <col className="diff__col-no" />
                <col className="diff__col-sign" />
                <col />
              </colgroup>
              <tbody>
                {hunks.map(({ hunk, lines }, hi) => (
                  <Fragment key={hi}>
                    <tr className="diff__hunk">
                      <td colSpan={4}>
                        <span className="diff__hunk-range">
                          {hunk.header.replace(/ @@.*$/, ' @@')}
                        </span>
                        {hunk.section && (
                          <span className="diff__hunk-section"> {hunk.section}</span>
                        )}
                      </td>
                    </tr>
                    {lines.map((l, li) => {
                      const notes = l.newNo !== null ? byLine.get(l.newNo) : undefined;
                      const flagged = notes && l.kind !== 'del';
                      return (
                        <Fragment key={li}>
                          <tr
                            className={`diff__line diff__line--${l.kind}${flagged ? ' is-flagged' : ''}`}
                          >
                            <td className="diff__no" aria-hidden="true">
                              {l.oldNo ?? ''}
                            </td>
                            <td className="diff__no" aria-hidden="true">
                              {l.newNo ?? ''}
                            </td>
                            <td className="diff__sign" aria-hidden="true">
                              {l.kind === 'add' ? '+' : l.kind === 'del' ? '−' : ''}
                            </td>
                            <td className="diff__code">
                              <span className="visually-hidden">
                                {l.kind === 'add' ? 'added: ' : l.kind === 'del' ? 'removed: ' : ''}
                              </span>
                              <code>
                                {l.tokens.length === 0 ? ' ' : null}
                                {l.tokens.map((t, ti) =>
                                  t.type === 'plain' ? (
                                    <Fragment key={ti}>{t.text}</Fragment>
                                  ) : (
                                    <span key={ti} className={`tk-${t.type}`}>
                                      {t.text}
                                    </span>
                                  ),
                                )}
                              </code>
                            </td>
                          </tr>
                          {flagged &&
                            notes.map((f) => (
                              <tr className="diff__noterow" key={`n${f.index}`}>
                                <td colSpan={4}>
                                  <FindingNote
                                    f={f}
                                    anchor={anchor}
                                    active={activeFinding === f.index}
                                  />
                                </td>
                              </tr>
                            ))}
                        </Fragment>
                      );
                    })}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        );
      })}
    </section>
  );
}
