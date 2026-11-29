---
name: response-letter-fill
description: "Fill a response-to-reviewers scaffold (made by response-letter-scaffold) from the REVISED manuscript: automatically detects the revision marks (blue/red text, highlight, tracked changes, or LaTeX \\textcolor/\\hl/latexdiff macros), maps every marked change to the reviewer comment it answers, writes the responses in the author's style, and inserts 'Revision k: (in Section X)' excerpts copied verbatim from the manuscript (tables, figures and equations included), then runs a consistency check. Works for IEEE (III.B numbering), Elsevier, IET and other journals (3.2 numbering). Use when the user says 根据修改稿写回复信, 填充回复信, fill the response letter, write responses from the revised manuscript, or provides a revised manuscript together with a response-letter scaffold."
---

# Response Letter Fill

Turn **scaffold + revised manuscript** into a finished response letter. The scaffold
fixes the structure (one slot per comment). This skill decides which marked
changes answer which comment, writes the responses, and quotes the changed text.

```
scaffold.docx ─┐                    ┌─> slots.json/.md (what to answer)
               ├─ read / extract ───┤
revised ms  ───┘                    └─> revisions.json/.md (what changed, where)
                         │
                you map + write fill.json
                         │
        fill_scaffold.py → Response_filled.docx → check_letter.py
```

## Inputs

| Input | Required | Notes |
|---|---|---|
| Scaffold `.docx` | yes | From **response-letter-scaffold**. If the user only has the reviewer comments, run that skill first. A hand-made letter in the same format also works. |
| Revised manuscript | yes | `.docx` with revisions marked (colour, highlight, shading or tracked insertions), or a LaTeX project (`main.tex` + optionally its `.aux`). For a PDF only, ask for the source; PDF text loses the marks and the section structure. |
| Original manuscript | no | Not needed. Marks in the revised file define the changes. |

## Workflow

Scripts are in `scripts/` (python-docx + lxml). Work on copies and never overwrite
the scaffold.

### 1. Extract what changed

```bash
python scripts/extract_revisions.py revised.docx -o revisions.json      # Word
python scripts/extract_revisions_tex.py main.tex -o revisions.json      # LaTeX (+ --aux main.aux)
```

- The **mark is auto-detected** (the dominant non-black colour, highlight, shading or
  tracked insertion; for LaTeX the most frequent marking macro). The script prints the
  candidates. If the choice looks wrong (for example, the author marked with red but
  green figure labels won), rerun with `--mark color:FF0000`, `--mark highlight:yellow`,
  `--mark ins`, or `--macros textcolor:red,hl`.
- **Sections are numbered the way Word displays them**: IEEE `Section III.B`, decimal
  `Section 3.2` (Elsevier/IET/Springer). This works from Word's automatic numbering or
  typed numbers. Empty headings that only carry a section break are skipped, as Word
  does. Captions give `Table II` / `Fig. 2`.
- **Read `revisions.md`**. It lists the section map and every block (`B001…`) with its
  section, kind (para / caption / table / figure / equation), marked percentage and text.
  Blocks that are only partly marked show both the marked sentences and the full
  paragraph.
- LaTeX: compile once so the `.aux` exists. Citations then become `[12]` and `\ref`s
  become `III-B`/`3.2`. Unresolved keys are reported. Tables and figures from LaTeX are
  inserted as `[[CHECK: insert Table II …]]` placeholders. Math stays as LaTeX source.

### 2. Read the slots

```bash
python scripts/read_scaffold.py scaffold.docx -o slots.json
```

`slots.md` lists every slot id with the comment it answers: `E1` (editor block),
`E1C2` (numbered editor comment), `R2C5` (Reviewer # 2, Comment#5). Slots that already
contain text are marked and left alone unless `--overwrite`.

### 3. Map changes to comments (the core judgment)

For **every** slot, decide:

1. **Which blocks answer this comment.** Match on meaning, not just keywords. A
   comment about "novelty vs existing reviews" maps to the related-work section and the
   comparison table; "validation evidence" maps to the validation section and its table.
   A block may serve several comments (repeat it). A comment may need blocks from
   several sections (one revision group per location).
2. **What the response says.** Follow `references/style-guide.md`. Describe the actual
   content of the chosen blocks. Name sections, tables and figures exactly as listed in
   the section map.
3. **How to quote.** Group blocks by location, in manuscript order unless the argument
   needs another order. For each block: `mode` `auto` (default; whole paragraph if ≥50%
   marked, otherwise only the marked sentences joined by " … "), `paragraph`, or
   `marked`. For a figure, include the figure block **and** its caption block. For a
   table, include its caption block and the table block.

Comments with no matching block (clarification, rebuttal, journal scope, positive
remarks): write the response without revisions. If the comment clearly asked for a
change and nothing matches, say so honestly and add
`[[CHECK: no matching revision found …]]`.

After mapping, look at every block used by no slot. Either it belongs to a comment
(add it), or it is an unrelated change (fine; mention notable ones in the editor
response). New reference-list entries are reported only as a count and are normally
not quoted.

Write `fill.json`:

```json
{
  "slots": {
    "E1":   {"response": ["We sincerely thank the Editor ...", "Specifically, ...", "Detailed responses ... below."]},
    "R1C1": {"response": ["Thanks for the comment. To highlight ...", "Specifically, Section II ..."],
             "revisions": [
               {"location": "Section II", "blocks": ["B005", "B006"]},
               {"location": "Table I", "blocks": ["B007"]},
               {"location": "Section III.B", "blocks": [{"id": "B018", "mode": "marked"}]}
             ]},
    "R5C5": {"response": ["Thank you for this comment. We respectfully believe ..."]}
  }
}
```

- `response`: list of paragraphs, plain text. `[[CHECK: …]]` renders yellow-highlighted.
- `location` can be left out: it defaults to the caption label (tables/figures) or the
  section. Use `"Abstract"`, `"Section I"`, `"Table II"`, `"Fig. 3"`, or a combined label
  such as `"Figures"` when quoting several figures together.
- One group gives `Revision: (in …)`. Several give `Revision 1 … k`. This numbering is
  automatic.

For long letters, write `fill.json` in parts (one reviewer at a time) and merge, rather
than in one pass.

### 4. Fill

```bash
python scripts/fill_scaffold.py --scaffold scaffold.docx --revisions revisions.json \
    --fill fill.json -o "<ID>_Response_to_Reviewers_filled.docx"
```

Blocks are copied from the manuscript XML, so italics, sub- and superscripts, OMML or
MathType equations, images and tables survive. Text is recoloured blue (`--color` to
change). Fields (citations, cross-references) are flattened to their displayed text.
Wide tables and images are scaled to the page. The script reports empty slots, unused
blocks and CHECK markers.

### 5. Check and look

```bash
python scripts/check_letter.py "<filled>.docx" --revisions revisions.json
soffice --headless --convert-to pdf "<filled>.docx"   # then view a few pages
```

Fix every ERROR (comment/response numbering, revision numbering, locations that don't
exist, quoted text not found in the manuscript) by editing `fill.json` and refilling.
Look at the rendered pages that contain a table, a figure and an equation.

`check_letter.py` also works on **any** letter in this format, including a hand-written
one. Run it on an existing letter against the current manuscript to catch quotes of an
outdated version.

### 6. Report

Give the user the filled `.docx` and a short summary:
- slots filled per reviewer, and any left empty
- `[[CHECK]]` markers to resolve (with slot ids)
- marked changes not quoted anywhere
- check results (all passed / what remains)

## Rules

1. Never invent a change. Every excerpt comes from a marked block, and every response
   claim matches the excerpts.
2. Never paraphrase inside an excerpt. Excerpts are copied verbatim by the script.
3. Don't touch the comment text or the structure of the scaffold. Fill slots only.
4. Write to a new file. Never overwrite the scaffold or the manuscript.
5. Use the manuscript's own section, table and figure numbering. Run `check_letter.py`
   before delivering.
