---
name: paper-download
description: Download the full text (PDF) of journal and conference papers through channels the user is entitled to - open-access copies, institutional IP access on a campus network or VPN, official publisher APIs, and an automated browser window where the user only handles logins or verification - into a new date-topic folder (for example 2026-12-14-ev-smart-charging), with renamed PDFs, a report, BibTeX and a queue for papers to fetch later. Use it whenever the user wants papers downloaded or collected, gives DOIs, titles, a reference list, a .bib/.ris file or a PDF whose references should be fetched, mentions 下载文献、下论文、帮我把这些文献下下来、校园网、机构权限、处理文献队列, or complains that only open-access papers can be fetched. Works only in a session running on the user's own machine.
---

# 文献下载（paper-download）

**完整规则和流程写在同目录的 `AGENTS.md`，先读它，再照着做。** 那份说明是给所有 AI 助手共用的（Claude、GPT、Gemini），所以规则只维护在那一处。

## 最常用的一条命令
```
python -I <本 skill 目录>/scripts/paperdl.py get <DOI/标题/文件...> --topic "<2–5 个英文单词>"
```
- 文件夹会建在 `config` 里设定的 `download_root` 下，命名为 `<今天日期>-<主题>`。
- 下载完成后读文件夹里的 `report.md`，用一两句话向用户汇报。

## 在 Claude 里使用的补充
- **找 Python**：系统 PATH 上没有 `python` 时，先找到可用的解释器，例如 conda 环境里的 `python.exe`。浏览器自动下载需要装有 Playwright 的那个环境。
- **运行时间**：有浏览器步骤时，命令可能要跑好几分钟。用足够长的超时（最多 600000 ms），或者放到后台运行。
- **窗口里出现登录或验证页时**：告诉用户去弹出的 Chrome 窗口里处理。不要用浏览器工具去点验证码。
- **`needs_manual`（主要是 Elsevier）**：用 `assist` 在用户平时的浏览器里打开页面，让用户点下载；或者建议用户申请 Elsevier API key，在用户自己的终端里用 `config set` 录入（可以用 run_in_terminal 帮用户启动这个命令）。不要通过对话收取密钥。

出版社差异、API 申请方法见 `references/publishers.md`。
