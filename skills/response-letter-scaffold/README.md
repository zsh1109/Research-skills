# response-letter-scaffold

A Claude skill that turns a decision letter (reviewer comments only) into a
**ready-to-fill Word response letter** in a fixed house format: every editor and
reviewer comment is transcribed verbatim into `Comment#n` / `Responses to Comment#n`
blocks with empty response slots.

只需要审稿意见，就能生成回复信框架（Word）：逐字转录每条意见，核对条数，Responses 处留空，
不写任何回复或修改正文。填写正文请用配套的 `response-letter-fill`。

## Layout

```
response-letter-scaffold/
├── SKILL.md                    # instructions Claude follows
├── assets/template.docx        # styles, page setup, header (the house format)
├── scripts/
│   ├── build_scaffold.py       # comments.json -> .docx (validates counts)
│   ├── count_items.py          # independent count of numbered comments per reviewer
│   └── letterfmt.py            # paragraph formats shared with response-letter-fill
├── references/journal-formats.md   # IEEE / IET / Elsevier / Springer / MDPI layouts
└── examples/comments.example.json
```

## Use

```bash
python scripts/count_items.py decision_letter.txt
python scripts/build_scaffold.py comments.json -o Response_to_Reviewers.docx
```

Requirements: Python 3.9+, `python-docx` (and `lxml`). Optional: LibreOffice to render a preview.

Install for Claude Code: copy this folder to `~/.claude/skills/response-letter-scaffold/`.
To change the house format, replace `assets/template.docx` (keep a "Heading 2" style) and
adjust `scripts/letterfmt.py`.
