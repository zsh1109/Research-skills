# response-letter-fill

A Claude skill that fills a response-letter scaffold (from `response-letter-scaffold`)
using the **revised manuscript**. It detects the revision marks, maps each change to the
comment it answers, writes the responses, and inserts `Revision k: (in Section X)`
excerpts copied verbatim from the manuscript, then checks the whole letter.

根据修改后的正文自动填充回复信：自动识别修改标记（蓝/红字、高亮、修订模式、LaTeX 宏），
判断每处修改对应哪条意见，撰写 Responses，逐字插入 Revision 摘录（表格、图片、公式保留），
并做一致性检查。适用于 IEEE（III.B）和 Elsevier / IET 等（3.2）编号体系。

## Layout

```
response-letter-fill/
├── SKILL.md
├── scripts/
│   ├── extract_revisions.py      # revised .docx -> revisions.json/.md (marks, sections, captions)
│   ├── extract_revisions_tex.py  # LaTeX (+ .aux) -> same format
│   ├── read_scaffold.py          # scaffold -> slots.json/.md
│   ├── fill_scaffold.py          # scaffold + revisions + fill.json -> filled .docx
│   ├── check_letter.py           # numbering / labels / references / verbatim-excerpt checks
│   ├── scaffold_parse.py         # letter structure parser
│   └── letterfmt.py              # paragraph formats (same as the scaffold skill)
├── references/style-guide.md     # how responses are written
└── examples/fill.example.json
```

## Pipeline

```bash
python scripts/extract_revisions.py revised.docx -o revisions.json
python scripts/read_scaffold.py scaffold.docx -o slots.json
# Claude writes fill.json (mapping + responses)
python scripts/fill_scaffold.py --scaffold scaffold.docx --revisions revisions.json \
       --fill fill.json -o Response_filled.docx
python scripts/check_letter.py Response_filled.docx --revisions revisions.json
```

`check_letter.py` also works on any hand-written letter in the same format. Run it
against the current manuscript to find quotes of outdated text or mismatched numbering.

Requirements: Python 3.9+, `python-docx`, `lxml`. Optional: LibreOffice for previews.
Install for Claude Code: copy this folder to `~/.claude/skills/response-letter-fill/`.
