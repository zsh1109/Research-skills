# paper-download

A literature-download tool for AI assistants (Claude Code, OpenAI Codex / ChatGPT agents,
Gemini CLI, Cursor, ...) and for humans. It fetches paper PDFs through channels the user is
entitled to: open-access copies, institutional IP access on a campus network or VPN, official
publisher APIs, and an automated browser window in which the user only handles logins and
verification pages. Every job gets its own folder named `<date>-<english-topic>` with renamed
PDFs, `report.md`, `references.bib` and a log. Papers that cannot be fetched now go into a queue.

一个给 AI 助手（也给人）用的文献下载工具。每次下载都新建一个 `日期-英文主题` 文件夹。下载渠道依次是：开源副本、校园网或 VPN 下的机构权限、出版社官方 API、工具自动操作的浏览器窗口。最后生成报告和 BibTeX。

**边界**：
- 不用影子图书馆；
- 不绕过人机验证（交给用户处理）；
- 不经手密码和密钥；
- 批量下载会限速。

## Layout

```
paper-download/
├── AGENTS.md                   # canonical instructions for any AI agent (read this first)
├── SKILL.md                    # Claude Code skill entry (points to AGENTS.md)
├── GEMINI.md                   # Gemini CLI entry (points to AGENTS.md)
├── scripts/paperdl.py          # the tool: get / assist / check / queue / config / ...
└── references/publishers.md    # per-publisher channels, test results, API sign-up steps
```

## Install

```bash
git clone https://github.com/zsh1109/Research-skills
pip install playwright pymupdf          # optional but recommended: browser channel + PDF checks
python -I Research-skills/skills/paper-download/scripts/paperdl.py config set download_root "D:/Papers"
```

- Playwright drives your installed Chrome (set `config set browser_channel msedge` for Edge).
  With no Chrome or Edge installed, run `python -m playwright install chromium`.
- **Claude Code**: copy the folder to `~/.claude/skills/paper-download/`.
- **Codex / GPT agents, Cursor**: keep an `AGENTS.md` in the folder where you run the agent,
  pointing to this tool (or copy this one).
- **Gemini CLI**: do the same with `GEMINI.md`.

## Use

```bash
python -I scripts/paperdl.py get 10.1109/TPWRS.2016.2616385 "Some paper title" refs.bib --topic "grid resilience"
python -I scripts/paperdl.py assist "D:/Papers/2026-12-14-grid-resilience"   # papers needing a click in your browser
python -I scripts/paperdl.py check                                           # campus / VPN / off-campus, per publisher
python -I scripts/paperdl.py queue run                                       # fetch the leftovers once on campus
python -I scripts/paperdl.py get "download-list.xlsx" --topic "td resilience"  # an Excel/CSV list: DOI or title column
python -I scripts/paperdl.py skip "D:/Papers/2026-12-14-td-resilience" 10.1049/iet-rpg:20070011 --reason "not subscribed"
python -I scripts/paperdl.py report "D:/Papers/2026-12-14-td-resilience"     # re-sync manifest, queue and report
```

**Tested on the TUM campus network (2026-12-14)**:

| Publisher | Channel | Result |
|---|---|---|
| IEEE | automated browser | ✅ (the PDF endpoint answers scripts with an empty HTTP 202, on and off campus; the browser window downloads it) |
| Springer Nature | script | ✅ for subscribed journals; non-subscribed ones are reported as `not_subscribed` |
| Wiley | automated browser | ✅ |
| Elsevier | — | ❌ blocks scripts and automated browsers. Use `assist` (you click Download in your own browser) or an Elsevier API key |

**Off campus without a VPN (tested 2026-12-14)**: the browser window asks you to sign in once per publisher
("Institutional Sign In" / "Access through your institution"); the rest of that publisher's papers then
download in the same signed-in window, and papers that failed before the sign-in are retried. `assist`
does the same in your own browser: it opens the first paper of each publisher for the sign-in, and the
others once that PDF arrives.

Excel lists: only the first sheet is read by default (`--sheet NAME` or `--sheet all` for others).
Moved a job folder? Run `report "<new place>"` to update its paths and the queue.

Only sessions running on your own machine carry the campus IP. Cloud agents only get open-access copies.
