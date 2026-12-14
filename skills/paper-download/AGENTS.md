# paper-download：给任何 AI 助手的使用说明

> 本文件是这个工具的**通用说明**，适用于任何能在用户电脑上执行命令的 AI 助手（Claude Code、OpenAI Codex/ChatGPT、Gemini CLI、Cursor 等）。
> `SKILL.md`（Claude）和 `GEMINI.md`（Gemini）都指向本文件。改规则时只改这里。

## 这个工具做什么

用户请你下载论文时，用 `scripts/paperdl.py` 获取全文 PDF。它会：
1. 为这次下载新建一个文件夹，命名为 `日期-英文主题`，例如 `2026-12-14-ev-smart-charging`；
2. 依次尝试以下渠道，都是用户有权使用的：
   - 开源副本；
   - 校园网或 VPN 下的机构 IP 权限；
   - 出版社官方 API；
   - 一个**由工具自动操作的浏览器窗口**；
3. 命名、归档、记日志，生成 `report.md` 和 `references.bib`。

拿不到的论文会说明原因，并进入待下载队列。

## 边界（必须遵守）

- **只用合法渠道**：开源副本、机构订阅、官方 API、用户本人的浏览器。不用 Sci-Hub、LibGen 等影子图书馆。
- **不绕过任何人机验证**：遇到验证码、"Are you a robot"、Cloudflare 检查，交给用户在浏览器窗口里完成。不要换伪装、隐身插件或反检测手段去规避。
- **不经手密码和密钥**：
  - 机构登录由用户在浏览器窗口里自己完成；
  - API 密钥由用户在自己的终端里运行 `config set` 录入（隐藏输入）；
  - 不要让用户把密码或密钥发到对话里。
- **克制批量**：默认同一网站间隔 5 秒以上，单批最多 30 篇。一次要下上百篇时，先和用户确认、分批进行。
- **下载前确认清单来源**：用户直接点名的论文可以直接下。清单如果是从某个文件里提取的（例如一篇 PDF 的参考文献），先把清单给用户确认。

## 运行环境

- Python 3.9+。基础功能只用标准库。
- 浏览器自动下载需要 Playwright：运行 `pip install playwright pymupdf`。它会使用电脑上已装的 Chrome；没有 Chrome 时运行 `python -m playwright install chromium`。
- 运行时加 `-I`：`python -I <本目录>/scripts/paperdl.py ...`，避免从当前目录加载同名模块。
- 状态目录 `~/.paper-download/`：
  - `config.json`：设置；
  - `queue.json`：待下载队列；
  - `browser-profile/`：工具专用的浏览器配置，登录状态会保留在这里。
- 第一次使用时设定默认下载位置（之后每次下载都建在它下面）：
  ```
  python -I scripts/paperdl.py config set download_root "<用户指定的文件夹>"
  ```

## 标准流程

### 1. 准备
- 从用户的请求中提取要下载的论文：DOI、标题、参考文献条目，或者 .bib/.ris/.txt 文件。
- 拟一个 **2–5 个英文单词的主题**，概括这批论文，例如 `ev smart charging`、`grid resilience hurricanes`。它会成为文件夹名的一部分。
- 用户说了下载位置就用 `--root`；没说就用配置里的 `download_root`。

### 2. 一条命令完成下载
```
python -I scripts/paperdl.py get <输入...> --topic "<英文主题>"
```
- 这条命令会建立 `<download_root>/<今天日期>-<主题>/`，然后：解析 DOI → 开源 → 脚本直连 → 官方 API → 浏览器窗口自动下载 → 生成报告。
- 中途可能弹出一个 Chrome 窗口，那是工具自己控制的。窗口里出现**登录页或验证页**时：
  - 告诉用户"请在弹出的浏览器窗口里完成登录或验证"；
  - 工具默认等 180 秒，可以用 `--human-wait` 调整；
  - 你自己不要去点验证。
- 有浏览器步骤时命令可能运行好几分钟。给足超时时间（例如 10 分钟），或者放到后台运行。不要因为它在等用户就把它杀掉。

### 3. 读报告，向用户汇报
读 `<文件夹>/report.md`，用一两句话告诉用户：
- 下好了几篇、放在哪里；
- `needs_manual`：需要用户在自己的浏览器里点一下（主要是 Elsevier），见第 4 步；
- `not_subscribed`：当前网络所属的学校没订这本刊。建议换另一所学校的网络或 VPN、走馆际互借，或向作者索取；
- `unresolved`：标题没能匹配到 DOI。把候选 DOI 给用户确认，确认后再下载；
- 其余状态的说明见下面的状态表。

### 4. 处理 `needs_manual`（Elsevier 等）
Elsevier 会对**被程序控制的浏览器**反复弹验证，点了也过不去，所以不能自动下载。有两个选择，问用户选哪个：
- **马上点一下（半自动）**：运行
  ```
  python -I scripts/paperdl.py assist "<文件夹>"
  ```
  - 它在**用户平时用的浏览器**里逐个打开论文：能直达 PDF 的（Wiley、IEEE、Springer）直接打开 PDF 地址；Elsevier 打开文章页，用户点一次 "View PDF"。
  - **Elsevier 每篇必须点一次**：它的 PDF 链接必须带着文章页里临时生成的授权参数。直接打开不带参数的 PDF 链接会报错 "There was a problem providing the content"（已实测）。要做到 0 次点击，只能用 Elsevier API key。
  - 默认用系统默认浏览器打开。用户想固定用某个浏览器时，运行 `config set assist_browser chrome`（或 `edge`、`firefox`）。设置"直接下载 PDF"的必须是同一个浏览器。
  - 工具同时盯着任务文件夹、"下载"、桌面和浏览器设置里的默认下载目录。用户存到哪里都行，PDF 一出现就自动改名、归档，并更新报告。默认等 15 分钟。
  - **要做到每篇只点一次**，用户的浏览器需要设置成"直接下载 PDF"，而不是在浏览器里打开 PDF。`assist` 会检查这一点，没设置时会输出 `TIP:` 提示。把这条提示转告用户，请用户自己改一次设置：
    - Chrome：在 `chrome://settings/content/pdfDocuments` 选 "Download PDFs"；
    - Edge：在 `edge://settings/content/pdfDocuments` 打开 "Always download PDF files"。
  - 如果浏览器每次都问"保存到哪里"，也建议用户关掉这个选项。
  - 不要替用户去改浏览器设置。
- **以后全自动**：用户申请 Elsevier API key（dev.elsevier.com，免费），然后在**用户自己的终端**里运行 `paperdl.py config set elsevier_api_key`，把 key 粘贴进去。配好后，在校园网或 VPN 下 Elsevier 也能全自动下载。

### 5. 队列
- `queue list`：查看还欠哪些论文。
- `queue run`：在校园网或 VPN 下补齐，每篇放回它原来的文件夹。
- 用户说"处理文献队列""我连上校园网了"时：先运行 `check`，再运行 `queue run`。

## 适用于哪些学校

工具本身**不绑定任何学校**。权限来自用户当时所在的网络：只要是订阅了数据库的校园网，或者学校的全局 VPN，出版社就会按 IP 认出机构，工具就能用。和学校有关的只有以下几点：
- **订阅范围各校不同**：工具按每篇论文的实际结果报告，没订的标为 `not_subscribed`，不会误判成"被拦截"。
- **`check` 的网络提示**：只认得 LRZ（TUM）和 CERNET（中国教育网，包括国内各高校）。其他网络显示 "unknown network"，但按出版社的权限探测照常有效。
- **校外访问方式**：
  - 全局 VPN 客户端（如 EasyConnect、aTrust、Cisco 等）会改变电脑的出口 IP，脚本和浏览器通道都能用；
  - **WebVPN**（网页版、改写网址）只在浏览器里有效：脚本通道用不了，`assist` 打开的原始网址也不经过 WebVPN。这种情况要么回校园网，要么在浏览器里通过 WebVPN 手动下载后用 `organize` 归档。
- **机构登录**：在出版社页面选 "Access through your institution"。国内高校一般走 CARSI，选自己学校；国外高校一般走 Shibboleth 或 eduGAIN。
- **中文数据库**：中国知网（CNKI）、万方不在自动通道里，只能手动下载，再用 `organize` 归档。CNKI 对批量下载限制很严。

## 状态说明

| 状态 | 含义 | 下一步 |
|---|---|---|
| `downloaded` | 已下载，来源写在 source 字段：open_access、publisher、ieee、elsevier_api、wiley_tdm、browser_auto、browser_manual | — |
| `needs_manual` | 自动方式都失败了，或者出版社拦截自动化浏览器（Elsevier） | `assist`，或者配置 API key |
| `not_subscribed` | 出版社页面显示付费墙：本网络所属学校没订这本刊 | 换另一所学校的网络或 VPN、馆际互借 |
| `failed` | 出错了 | 看 note 字段 |

## 命令速查

| 命令 | 作用 |
|---|---|
| `get <输入...> --topic "<主题>" [--root DIR]` | 一条命令完成全部下载（最常用） |
| `assist "<文件夹>"` | 在用户自己的浏览器里打开待下论文，自动归档用户下载的 PDF |
| `check` | 检测当前网络和各出版社的权限 |
| `queue list` / `queue run` | 查看、补齐待下载队列 |
| `config show` / `config set <key> [value]` | 设置：`download_root`、`browser_channel`（chrome 或 msedge），以及密钥（隐藏输入） |
| `resolve`、`fetch`、`organize`、`bib` | 分步命令：解析、只用脚本下载、归档手动下载的文件、导出 BibTeX |

各出版社的差异、官方 API 的申请方法：见 `references/publishers.md`。
