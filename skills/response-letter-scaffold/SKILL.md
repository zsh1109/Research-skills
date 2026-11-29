---
name: response-letter-scaffold
description: "Build the Word (.docx) skeleton of a response-to-reviewers letter from the decision letter / reviewer comments ONLY: every editor and reviewer comment transcribed verbatim into the author's house format (Comment#n / Responses to Comment#n), with empty response slots and no drafted text. Use when the user says 写回复信框架, 回复信模板, response letter scaffold/skeleton/template, bootstrap response letter, or has just received reviewer comments (IEEE, Elsevier, IET, Springer, MDPI, etc.) and wants the letter set up. The filled version is produced afterwards by the response-letter-fill skill."
---

# Response Letter Scaffold

Turn a decision letter into a **compile-free, ready-to-fill Word response letter** in the
author's format. This skill is a **transcriber, not a writer**: it never drafts responses
and never adds revision excerpts. Its only job is to get every comment into the right
slot, verbatim, with nothing dropped.

The only required input is the reviewer comments. Manuscript number and title are taken
from the decision letter when present.

## Output format (fixed — reproduced from `assets/template.docx`)

```
Manuscript Number: <id>                     (label bold)
Paper Title: <title>                        (label bold)
Response to the editor and reviewers        (bold)
*************************************
Editor’s Comments:                          (bold)
    <editor text, italic>
Response to Editor’s comments:              (Heading 2: bold + underline)
    <EMPTY SLOT>
*************************************
Reviewers’ Comments:                        (bold)
I. Reviewer # 1:                            (bold)
    <reviewer's overall assessment, italic, no response>
Comment#1:                                  (Heading 2)
    <comment text, italic>
Responses to Comment#1:                     (bold + underline)
    <EMPTY SLOT>
Comment#2: ...
*************************************
II. Reviewer # 2: ...
```

Times New Roman, A4, page number in header — all inherited from the template. Never
restyle by hand; always build through `scripts/build_scaffold.py`.

## Workflow

### 1. Get the comments as text

Accept whatever the user has: pasted text, `.txt/.md`, `.docx`, `.pdf`, `.eml`, or a
ScholarOne / Editorial Manager HTML paste.

- `.docx` → `pandoc -t plain --wrap=none file.docx` (or python-docx)
- `.pdf` → `pdftotext -layout file.pdf -`
- HTML pastes (`<font color=...>`, `<br>`) → strip the tags, keep the text unchanged

Pull **manuscript number** and **paper title** from the letter (e.g. `Manuscript ID
TSMC-..`, `Ms. Ref. No.: ..`, `entitled "..."`). If either is missing, ask the user once.
Use the label the journal uses if obvious (`Manuscript ID` for ScholarOne, `Manuscript
Number` for Editorial Manager); default `Manuscript Number`.

See `references/journal-formats.md` for how IEEE, IET, Elsevier and others lay out the
comments.

### 2. Independent count first

```bash
python scripts/count_items.py decision_letter.txt
```

This gives a heuristic count of numbered items per section (E1, R1, R2…). Read the source
and settle the **true** number of comments per reviewer; write them into
`expected_counts`. The build script aborts if the JSON disagrees — this guards against the
one failure that matters: silently dropping or merging a comment.

### 3. Parse into `comments.json`

```json
{
  "manuscript_number": "TSMC-25-01-0123",
  "manuscript_number_label": "Manuscript Number",
  "paper_title": "An Example Paper Title ...",
  "editors": [
    {"name": "Editor", "leading": ["paragraph", "..."], "comments": []}
  ],
  "reviewers": [
    {"number": 1,
     "leading": ["overall assessment paragraph(s)"],
     "comments": [
       {"source_label": "1", "text": ["paragraph 1 of the comment", "paragraph 2"]},
       {"source_label": "2", "group": "Minor comments:", "text": ["..."]}
     ]}
  ],
  "expected_counts": {"E1": 0, "R1": 9, "R2": 15}
}
```

Parsing rules — **verbatim is the whole point**:

- **Copy text exactly.** No paraphrasing, no spelling fixes, no reordering, no
  summarising. Keep math, symbols, quotes, and the reviewer's own typos. Keep paragraph
  breaks as separate list items. Remove only the item's own leading number (`1.`, `(2)`,
  `Comment 3:`), since the letter renumbers as `Comment#n`, and record it in `source_label`.
- **Leading text** = everything in a reviewer section before the first numbered item
  (summary or overall assessment). It's printed in italics under the reviewer heading and
  gets no response slot.
- **Numbered items**: one per numbered item in the source. Sub-items `(a)`, `(b)`, `i.`,
  `1.1` stay **inside** their parent comment. Never split or merge numbered items.
- **Restarted numbering** (`Major comments: 1–5`, `Minor comments: 1–3`): keep each item as
  its own comment. Set `group` to the reviewer's own heading line, verbatim. The letter
  numbers comments continuously (Comment#1–#8) and prints the group line once.
- **Bullets instead of numbers**: each bullet is one comment.
- **Unnumbered prose with several distinct requests**: keep the summary paragraph as
  `leading`, and make each following paragraph that raises a point its own comment. Tell
  the user that you split it by paragraph.
- **A reviewer with only a paragraph** ("The authors addressed my concerns."): put it in
  `leading` with `comments: []`. The script turns it into Comment#1 automatically.
- **Trailing text after the last item**: if it asks for something, make it a final
  comment. If it is only a closing remark ("I recommend minor revision."), append it to
  `leading` and mention this in your report.
- **Editors**: one entry per distinct editor voice (Associate Editor, Editor-in-Chief,
  Guest Editor…). `name` controls the headings (`name = "Associate Editor"` gives
  `Associate Editor’s Comments:` / `Response to Associate Editor’s comments:`). If an editor
  numbers their points, put them in `comments`; otherwise use `leading` only. If the editor
  only says "see reviewers' comments" with no text worth quoting, keep it anyway. Leave
  out boilerplate (signatures, deadlines, submission instructions, "Comments to the
  Editor" that are confidential).
- **Reviewer `number`** = the number the journal gave (Reviewer 1, 2, 4… gaps allowed). The
  Roman prefix (I., II., III.) is the position in the letter.

### 4. Build

```bash
python scripts/build_scaffold.py comments.json -o "<ID>_Response_to_Reviewers.docx"
```

- Uses `assets/template.docx` (the author's own styles, page setup, header).
- Refuses to overwrite an existing file unless `--force`.
- `--placeholder "TODO"` puts a marker in every empty slot; the default is a truly empty
  paragraph.
- Exits non-zero on count mismatches, empty comments, or duplicate reviewer numbers. Fix
  the JSON; never bypass the check.

### 5. Verify and report

- Optionally render to check: `soffice --headless --convert-to pdf <file>.docx`, then look
  at page 1–2.
- Re-read 2–3 random comments in the docx against the source to confirm they match
  word for word.
- Tell the user: output file, counts per section (`E1: 1 block · R1: 9 · R2: 15 …`), and
  any judgment calls (split prose, trailing remarks, restarted numbering). Next step: fill
  it manually or run **response-letter-fill** with the revised manuscript.
- Keep `comments.json` next to the docx; the fill skill can reuse it.

## Rules

1. Verbatim transcription; nothing paraphrased, merged, split or dropped.
2. No response text, no revision text, no "We thank the reviewer…" anywhere.
3. Count check before writing; abort on mismatch.
4. Never overwrite an existing letter without asking.
5. Format comes only from the template via the script; no manual restyling.
