/** Minimal parser for `git diff` unified diffs, enough to render and annotate patches. */

export type LineKind = 'context' | 'add' | 'del';

export interface DiffLine {
  kind: LineKind;
  text: string;
  /** Line number in the pre-image (null for added lines). */
  oldNo: number | null;
  /** Line number in the post-image (null for deleted lines). */
  newNo: number | null;
}

export interface Hunk {
  header: string;
  /** Text after the second @@, usually the enclosing def or class. */
  section: string;
  oldStart: number;
  newStart: number;
  lines: DiffLine[];
}

export type FileStatus = 'modified' | 'added' | 'deleted' | 'renamed';

export interface FileDiff {
  /** Post path, or the pre path for deletions. */
  path: string;
  oldPath: string | null;
  status: FileStatus;
  hunks: Hunk[];
  added: number;
  removed: number;
}

const HUNK_RE = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$/;

function stripPrefix(p: string): string | null {
  if (p === '/dev/null') return null;
  return p.replace(/^[ab]\//, '');
}

export function parseUnifiedDiff(text: string): FileDiff[] {
  const files: FileDiff[] = [];
  let file: FileDiff | null = null;
  let hunk: Hunk | null = null;
  let oldNo = 0;
  let newNo = 0;

  const lines = text.replace(/\r\n/g, '\n').split('\n');
  if (lines[lines.length - 1] === '') lines.pop();

  const startFile = (path: string, oldPath: string | null): FileDiff => {
    const f: FileDiff = { path, oldPath, status: 'modified', hunks: [], added: 0, removed: 0 };
    files.push(f);
    hunk = null;
    return f;
  };

  for (const line of lines) {
    if (line.startsWith('diff --git ')) {
      const m = /^diff --git a\/(.+?) b\/(.+)$/.exec(line);
      file = startFile(m?.[2] ?? '', m?.[1] ?? null);
      continue;
    }
    if (
      hunk === null ||
      !/^[ +\-\\]/.test(line) ||
      line.startsWith('--- ') ||
      line.startsWith('+++ ')
    ) {
      // Header territory: file metadata lines between `diff --git` and the first hunk.
      if (line.startsWith('--- ')) {
        const p = stripPrefix(line.slice(4).trim());
        if (!file) file = startFile(p ?? '', p);
        file.oldPath = p;
        if (p === null) file.status = 'added';
        hunk = null;
        continue;
      }
      if (line.startsWith('+++ ')) {
        const p = stripPrefix(line.slice(4).trim());
        if (!file) file = startFile(p ?? '', null);
        if (p === null) {
          file.status = 'deleted';
          file.path = file.oldPath ?? file.path;
        } else {
          file.path = p;
          if (file.status === 'modified' && file.oldPath && file.oldPath !== p)
            file.status = 'renamed';
        }
        continue;
      }
      if (line.startsWith('new file mode')) {
        if (file) file.status = 'added';
        continue;
      }
      if (line.startsWith('deleted file mode')) {
        if (file) file.status = 'deleted';
        continue;
      }
      if (line.startsWith('rename from ') && file) {
        file.oldPath = line.slice('rename from '.length);
        file.status = 'renamed';
        continue;
      }
      if (line.startsWith('rename to ') && file) {
        file.path = line.slice('rename to '.length);
        continue;
      }
    }
    const m = HUNK_RE.exec(line);
    if (m) {
      if (!file) file = startFile('', null);
      oldNo = Number(m[1]);
      newNo = Number(m[3]);
      const h: Hunk = {
        header: line,
        section: (m[5] ?? '').trim(),
        oldStart: oldNo,
        newStart: newNo,
        lines: [],
      };
      file.hunks.push(h);
      hunk = h;
      continue;
    }
    if (!hunk || !file) continue;
    const h: Hunk = hunk;
    const sign = line[0];
    const body = line.slice(1);
    if (sign === '+') {
      h.lines.push({ kind: 'add', text: body, oldNo: null, newNo: newNo++ });
      file.added++;
    } else if (sign === '-') {
      h.lines.push({ kind: 'del', text: body, oldNo: oldNo++, newNo: null });
      file.removed++;
    } else if (sign === ' ') {
      h.lines.push({ kind: 'context', text: body, oldNo: oldNo++, newNo: newNo++ });
    }
    // "\ No newline at end of file" is ignored.
  }
  return files;
}

export function diffStats(files: FileDiff[]): { files: number; added: number; removed: number } {
  return files.reduce(
    (acc, f) => ({
      files: acc.files + 1,
      added: acc.added + f.added,
      removed: acc.removed + f.removed,
    }),
    { files: 0, added: 0, removed: 0 },
  );
}
