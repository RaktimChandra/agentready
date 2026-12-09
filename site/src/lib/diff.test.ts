import { describe, expect, it } from 'vitest';

import { diffStats, parseUnifiedDiff } from './diff';

const MODIFIED = `diff --git a/pkg/mod.py b/pkg/mod.py
index 294bfc3..1ead9bb 100644
--- a/pkg/mod.py
+++ b/pkg/mod.py
@@ -15,6 +15,8 @@ def _localise(value, use_l10n=None):
 
 def format_date(value, fmt=None):
     """Doc."""
+    if value is None:
+        return ""
     fmt = fmt or settings.DATE_FORMAT
-    rendered = value.strftime(fmt)
+    rendered = value.strftime(fmt) or ""
     return _localise(rendered)
`;

const ADDED = `diff --git a/reproduce.py b/reproduce.py
new file mode 100644
index 0000000..ac8f574
--- /dev/null
+++ b/reproduce.py
@@ -0,0 +1,2 @@
+from pkg.mod import format_date
+print(format_date(None))
`;

describe('parseUnifiedDiff', () => {
  it('parses a modified file with line numbers on both sides', () => {
    const [f] = parseUnifiedDiff(MODIFIED);
    expect(f?.path).toBe('pkg/mod.py');
    expect(f?.status).toBe('modified');
    expect(f?.added).toBe(3);
    expect(f?.removed).toBe(1);
    const h = f?.hunks[0];
    expect(h?.section).toBe('def _localise(value, use_l10n=None):');
    expect(h?.lines[0]).toEqual({ kind: 'context', text: '', oldNo: 15, newNo: 15 });
    const firstAdd = h?.lines.find((l) => l.kind === 'add');
    expect(firstAdd).toEqual({
      kind: 'add',
      text: '    if value is None:',
      oldNo: null,
      newNo: 18,
    });
    const del = h?.lines.find((l) => l.kind === 'del');
    expect(del?.oldNo).toBe(19);
    const last = h?.lines[h.lines.length - 1];
    expect(last).toMatchObject({ kind: 'context', oldNo: 20, newNo: 22 });
  });

  it('recognises new files and handles several files in one patch', () => {
    const files = parseUnifiedDiff(MODIFIED + ADDED);
    expect(files.map((f) => [f.path, f.status])).toEqual([
      ['pkg/mod.py', 'modified'],
      ['reproduce.py', 'added'],
    ]);
    expect(files[1]?.hunks[0]?.lines[1]?.newNo).toBe(2);
    expect(diffStats(files)).toEqual({ files: 2, added: 5, removed: 1 });
  });

  it('recognises deletions and renames', () => {
    const del = parseUnifiedDiff(
      'diff --git a/old.py b/old.py\ndeleted file mode 100644\n--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x = 1\n',
    );
    expect(del[0]).toMatchObject({ path: 'old.py', status: 'deleted', removed: 1 });
    const ren = parseUnifiedDiff(
      'diff --git a/a.py b/b.py\nsimilarity index 100%\nrename from a.py\nrename to b.py\n',
    );
    expect(ren[0]).toMatchObject({ path: 'b.py', oldPath: 'a.py', status: 'renamed' });
  });

  it('accepts diffs without a git header and ignores no-newline markers', () => {
    const files = parseUnifiedDiff(
      '--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n\\ No newline at end of file\n',
    );
    expect(files).toHaveLength(1);
    expect(files[0]?.hunks[0]?.lines.map((l) => l.kind)).toEqual(['del', 'add']);
  });

  it('returns nothing for an empty patch', () => {
    expect(parseUnifiedDiff('')).toEqual([]);
  });
});
