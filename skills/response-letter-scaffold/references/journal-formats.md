# How decision letters lay out comments

Use this to find section boundaries and numbering. Wording varies by journal; the
structure is what matters.

## IEEE (ScholarOne Manuscripts) — Transactions, Access, Letters

```
Manuscript ID TSMC-25-01-0123 entitled "..." ...
Associate Editor Comments to the Author:          <- editor block (may be absent)
...
Reviewer(s)' Comments to Author:
Reviewer: 1
Comments to the Author
<summary paragraph>
1. ...
2. ...
Reviewer: 2
Comments to the Author
...
```

- `Editor-in-Chief` / `Editor's Comments to Author` may appear as a second editor block.
- Pasted text often contains `<font color="#...">`, `<br>`, `&nbsp;`; strip them.
- "There are no comments. Please check to see if comments were included as a file
  attachment…" means the comments are in an attachment. Ask the user for that file, and
  meanwhile keep the sentence verbatim as the reviewer's text.
- Manuscript number label: `Manuscript ID`.

## IET (ScholarOne, or ReView on Wiley)

The layout is close to IEEE: `Reviewer: 1` / `Comments to the Author`. IET letters often add
an `Editor's comments to the author:` block and sometimes number reviewers `Reviewer 1`
without a colon.

## Elsevier (Editorial Manager)

```
Ms. Ref. No.:  IJEPES-D-25-01234
Title: ...
Editor's comments / Comments from the editors and reviewers:
Reviewer #1: <summary> ... 1) ... 2) ...
Reviewer #2: ...
```

- Reviewer text often starts on the same line as `Reviewer #1:`.
- Numbering styles mix `1)`, `1.`, `(1)`, `Comment 1:`, `Q1`.
- Often split into `Major comments` / `Minor comments` with numbering restarting at 1;
  use `group`.
- Label: `Manuscript Number`.

## Springer / Nature (SNAPP, Editorial Manager)

`Reviewer #1 (Remarks to the Author):`, often long unnumbered prose. Apply the
prose-splitting rule and tell the user you split it.

## MDPI (SuSy)

Comments are often `Point 1:` / `Comments 1:` tables. Treat each point as one comment.

## Common traps

- Numbered lists **quoted from the manuscript** inside a comment are not new comments.
- Line numbers ("Line 123: ...") used as item starts: each line reference is one comment,
  unless the reviewer clearly groups them under one number.
- Attachments: if comments come as a PDF/Word attachment, parse that file the same way.
- Duplicated reviewer blocks (the same reviewer pasted twice): merge only if the texts
  are identical. Otherwise ask.
