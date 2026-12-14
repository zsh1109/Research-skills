# paper-download

A Claude skill that downloads the full text of papers through channels the user is
entitled to: open-access copies, institutional IP access (campus network or full-tunnel
VPN), official publisher text-mining APIs, and the user's own browser with institutional
login. It renames and files the PDFs, logs every attempt, and keeps a queue of papers to
fetch later from campus.

用你**有权使用**的渠道下载论文全文：开源副本、校园网或全局 VPN 下的机构 IP 权限、出版社官方 TDM API，以及你在自己浏览器里的机构登录。下载后统一命名、归档、记日志；暂时拿不到的论文进入队列，连上校园网时一次补齐。

**边界**：不使用影子图书馆，不绕过人机验证，不代输密码，批量下载会限速。

## Layout

```
paper-download/
├── SKILL.md                    # 工作流与边界
├── scripts/paperdl.py          # check / resolve / fetch / queue / organize / bib
└── references/publishers.md    # 各出版社通道、机构登录、Elsevier/Wiley API 配置
```

## Quick start

```bash
python -I scripts/paperdl.py check                                   # 现在有没有机构权限
python -I scripts/paperdl.py resolve refs.bib "Some paper title" 10.1038/xxxx -o D:/papers/manifest.json
python -I scripts/paperdl.py fetch D:/papers/manifest.json --dest D:/papers
python -I scripts/paperdl.py queue list                              # 还欠哪些
python -I scripts/paperdl.py queue run                               # 回到校园网后补齐
python -I scripts/paperdl.py organize --dest D:/papers               # 归档浏览器里手动下载的 PDF
python -I scripts/paperdl.py bib D:/papers/manifest.json -o D:/papers/references.bib
```

Requirements: Python 3.9+ (standard library only). Optional: PyMuPDF (`pip install pymupdf`)
for page-count checks and matching browser-downloaded files.

Use it in a **local** Claude Code session: only scripts on your own machine carry the campus
IP. Install: copy this folder to `~/.claude/skills/paper-download/`.
