---
name: paper-download
description: Download the full text (PDF) of journal and conference papers through channels the user is entitled to - open-access copies, institutional IP access on a campus network or VPN, official publisher APIs, and an automated browser window where the user only handles logins or verification - into a new date-topic folder (for example 2026-12-14-ev-smart-charging), with renamed PDFs, a report, BibTeX and a queue for papers to fetch later. Use it whenever the user wants papers downloaded or collected, gives DOIs, titles, a reference list, a .bib/.ris file, an Excel/CSV download list (下载清单.xlsx) or a PDF whose references should be fetched, mentions 下载文献、下论文、帮我把这些文献下下来、校园网、机构权限、处理文献队列, or complains that only open-access papers can be fetched. Works only in a session running on the user's own machine.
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
- **找 Python**：系统 PATH 上没有 `python` 时，先用 Read 读 `~/.paper-download/config.json`，找到 `download_root`。那个文件夹里的 AGENTS.md 记着本机装好 Playwright 和 PyMuPDF 的解释器路径。用 PowerShell 传中文路径时，先设 `[Console]::OutputEncoding = [Text.Encoding]::UTF8` 和 `$env:PYTHONIOENCODING = "utf-8"`。
- **清单文件**：.xlsx/.csv 直接作为 `get` 的输入，不要自己解析，基础环境里常常没有 openpyxl。xlsx 默认只读第一个工作表，工具会列出没读的表；先看一眼各表内容，别的表也要下时才加 `--sheet`。路径报 `input file not found` 时，用 Glob 按文件名搜索（例如 `**/*下载清单*.xlsx`），找到后在汇报里说明实际用的是哪个文件。
- **校外不用 VPN**：用户在校外时，不要先劝用户连 VPN。直接运行 `get`，并提前告诉用户：每个出版社会在工具窗口里请你登录一次，之后这个出版社的论文都在同一个窗口里自动下载。Elsevier 转到 `assist` 时，也只需在第一篇登录一次。
- **任务文件夹被移走后**：用户常把下好的文件夹挪进项目文件夹。再处理这个文件夹前，先用 Glob 找到新位置，再对它运行 `report`。
- **运行时间**：有浏览器步骤时，命令可能要跑好几分钟。放到后台运行（run_in_background），并在启动的同一条回复里提醒用户：会弹出一个单独的 Chrome 窗口，出现验证页或登录页时请在那个窗口里处理。
- **后台进度**：输出逐行实时写入。用户问进度或说"继续"时，读输出文件的最新几行；看到 `please handle it in the browser window titled '…'` 或 `please sign in ONCE` 就把窗口标题告诉用户。工具会自己把窗口提到最前面。用户仍说看不到时，用 `Get-Process chrome | Where-Object MainWindowTitle` 找到这个窗口，告诉用户它在哪块屏幕上。
- **窗口里出现登录或验证页时**：让用户自己处理。不要用浏览器工具或 computer-use 去点验证码。
- **`needs_manual`（主要是 Elsevier）**：用 `assist` 在用户平时的浏览器里打开页面，让用户点下载。启动前把 AGENTS.md 里关于 ScienceDirect 安全验证页的提示转告用户：每篇停在新标签页上等下载开始，验证页要切到前台才会通过。也可以建议用户申请 Elsevier API key，在用户自己的终端里用 `config set` 录入（可以用 run_in_terminal 帮用户启动这个命令）。不要通过对话收取密钥。
- **用户说"我点了，你看看"**：先查任务文件夹和 `assist` 的输出，说清楚还差哪几篇。原因不明时，可以在用户同意后用 computer-use 申请 Google Chrome 的只读权限（read 级），截图看那几个标签页，确认后释放（app_release）。
- **停掉命令后**：如果用 TaskStop 停了 `assist` 或 `get`，再运行一次 `report "<文件夹>"`，让 manifest、队列和报告与实际文件一致，然后再汇报。
- **用户不要某篇了**：运行 `skip "<文件夹>" <DOI> --reason "<原因>"`。用户只说"不用管"时，至少运行 `queue remove <DOI>`。

出版社差异、API 申请方法见 `references/publishers.md`。
