---
name: paper-download
description: Download the full text (PDF) of journal and conference papers through channels the user is entitled to - open-access copies, institutional IP access on a campus network or full-tunnel VPN, official publisher text-mining APIs, and the user's own browser with institutional login - then rename, file and log them, and keep a queue of papers to fetch later from campus. Use it whenever the user wants papers downloaded or collected, gives DOIs, titles, a reference list, a .bib/.ris file or a PDF whose references should be fetched, mentions 下载文献、下论文、帮我把这些文献下下来、校园网、机构权限、处理文献队列, or complains that only open-access papers can be fetched. Works best in a local Claude Code session, since only scripts on the user's own machine carry the campus IP.
---

# 文献下载（paper-download）

用你**有权使用**的渠道下载论文全文：
- 开源副本；
- 校园网或全局 VPN 下的机构 IP 权限；
- 出版社官方的 TDM API；
- 你自己浏览器里的机构登录。

下载完成后统一命名、归档、记日志。暂时拿不到的论文记进队列，等连上校园网时补齐。

**这个 skill 为什么在本地才好用**：出版社按 IP 判断机构权限。只有在用户电脑上运行的脚本，才带着校园网或 VPN 的 IP。云端会话的 IP 不是学校的，只能拿到开源文献。

## 边界（先读）

- **只走合法渠道**：开源副本、机构订阅、官方 API、用户本人的浏览器登录。不使用 Sci-Hub、LibGen 等影子图书馆，也不抓取 ResearchGate 之类的站点。
- **不绕过任何人机验证**：遇到 Cloudflare 的 "Just a moment"、验证码、"verify you are human"，就停下，交给用户在浏览器里处理。脚本如实标明自己的身份，不伪装成浏览器，不用任何反检测工具。
- **不碰密码**：机构登录（Shibboleth、"Access through your institution"、CARSI）由用户本人在浏览器里输入账号密码。
- **克制批量**：出版社的订阅协议普遍禁止系统性批量下载，违规可能让整个学校的 IP 被封。
  - 脚本默认同一网站两次请求之间间隔 5 秒以上，单次最多 30 篇；
  - 遇到 429 或人机验证，就暂停该网站；
  - 一次请求下载上百篇时，先和用户确认、分批进行。
- **下载前确认清单**：用户在消息里直接点名的论文，可以直接下载。清单如果来自文件（例如从某篇 PDF 的参考文献里提取的），先把清单（篇数、标题、出版社）给用户确认，再下载。

## 环境

- 脚本：`scripts/paperdl.py`，只依赖 Python 3.9+ 标准库。装了 PyMuPDF（`fitz`）时，会额外校验 PDF 页数，并能识别浏览器下载的文件。
- 运行：`python -I <skill 目录>/scripts/paperdl.py <子命令> …`。加 `-I` 是为了避免从当前目录加载同名模块。
  - Python 不在 PATH 上时，先找到它，例如 `C:\Users\<用户>\miniconda3\python.exe`。
- 状态目录：`~/.paper-download/`。
  - `queue.json` 是跨会话的待下载队列；
  - `config.json` 是可选的 API 密钥配置（见 `references/publishers.md`）；
  - 也可以用环境变量 `PAPERDL_HOME` 指定状态目录。
- 每个下载目录里会生成 `_download_log.csv`，记录每篇的状态、来源和文件名，也用来去重。
- **API 密钥**由用户本人录入：
  - 在用户的终端里运行 `paperdl.py config set elsevier_api_key`（或 `wiley_tdm_token`），用户粘贴密钥。输入不显示，Claude 不经手，也不要让用户把密钥贴到对话里。
  - `config show` 只显示每个密钥是否已设置，不显示内容。
  - 申请方法见 `references/publishers.md` 第 4 节。

## 工作流

### 1. 确定保存目录
用户每次都会说下载到哪个文件夹。没说的话，问一句，不要自己选。

### 2. 检测网络
```
python -I scripts/paperdl.py check
```
`check` 按出版社分别探测权限（`entitled`）：
- IEEE；
- Springer Nature（用的是一篇 Nature Energy 文章）；
- 配置了密钥时，还会探测 Elsevier API 和 Wiley TDM。

**同一所学校对不同期刊的订阅也不一样**，例如 TUM 订了 Nature 正刊，却没订 Nature Energy。所以 `mode` 只是总体判断：
- `campus`：至少一家出版社认出了机构权限；
- `campus-network (...)`：IP 是学校网络，但探测的几本刊都没权限，要看具体期刊；
- `off-campus`：既不是学校网络，也没有权限。

还会给出 IP 所属网络的提示：LRZ 对应 TUM 或 TUM VPN，CERNET 对应国内高校网络（例如东南大学）。把结果用一句话告诉用户。

### 3. 解析输入 → 清单
```
python -I scripts/paperdl.py resolve <DOI|标题|refs.bib|refs.ris|list.txt> ... -o <dest>/manifest.json
```
- 支持多种输入：DOI、doi.org 链接、论文标题、完整参考文献条目、.bib、.ris、每行一条的 .txt。
- 标题会通过 Crossref 反查 DOI。相似度不够的列为 `UNRESOLVED`，并附候选 DOI，**让用户确认**，不要自己猜。
- 用户给的是一篇 PDF 的参考文献时：先用 PyMuPDF 抽出参考文献列表，整理成每行一条的 txt，再 resolve。下载前把清单给用户确认。

### 4. 下载
```
python -I scripts/paperdl.py fetch <dest>/manifest.json --dest <dest>
```
每篇按以下顺序尝试：
1. OpenAlex 找到的开源 PDF（包括出版社 OA 版本和机构仓库里的作者版本）；
2. 出版社直链：Nature 和 Springer；
3. IEEE Xplore 的 PDF 接口（在校园网或 VPN 下可用，已实测）；
4. 官方 API：配置了 Elsevier key 或 Wiley TDM token 时使用；
5. 落地页里的 `citation_pdf_url`（MDPI、Frontiers 等）。

脚本会校验结果确实是 PDF、不是登录页或单页预览，并命名为 `第一作者_年份_标题前几个词.pdf`。

结果状态：
- `downloaded`：已下载。
- `needs_browser`：出版社网站拦截脚本，而且没有配置对应的 API 密钥。处理方法见第 5 步。
- `not_subscribed`：出版社页面显示付费墙，说明**当前网络所属的学校没订这本刊**。这种情况在浏览器里也打不开。处理方法：
  1. 换另一所学校的网络或 VPN 再试（TUM 和东南大学的订阅不同）；
  2. 通过图书馆的馆际互借、文献传递获取；
  3. 向作者索取。
- `failed`：出错，看 note 字段里的原因。

除 `downloaded` 外，其余状态的论文都会自动进入队列。

### 5. 处理 `needs_browser`（浏览器通道）
如果是 Elsevier 或 Wiley 的论文，而用户还没配置密钥，先建议用户申请（一次申请，以后在校园网下就能全自动下载）。在此之前，先走下面的浏览器通道。
先用一张表告诉用户：哪些已经下好、哪些需要浏览器、为什么。然后按情况选一种做法：

- **在校园网或全局 VPN 下**：在用户自己的浏览器里打开这些论文的 doi.org 链接，通常直接就是全文，点下载即可。
- **在校外**：给用户三个选择：
  1. 连学校的全局 VPN，然后重新运行 `queue run`；
  2. 在出版社页面点 "Access through your institution"，选 TUM 或东南大学登录（用户本人输入密码），然后下载；
  3. 先留在队列里，回到校园网再处理。
- **有 Claude in Chrome 扩展时**：可以用它在用户的 Chrome 里打开页面、点 PDF 下载按钮。遇到登录页或人机验证就停下，请用户自己完成。
- **没有浏览器工具时**：把落地链接列成可点击的清单，让用户自己点开下载。

用户下载完成后，运行：
```
python -I scripts/paperdl.py organize --dest <dest> [--downloads <浏览器下载目录>] [--since 180]
```
它会按 DOI 或标题，把"下载"文件夹里新出现的 PDF 认领、改名、移入目标目录，并从队列中删除。

### 6. 队列（跨会话）
- `queue list`：查看还欠哪些论文、各自要下到哪个目录。
- `queue run`：在校园网或 VPN 下补齐，每篇按入队时记录的目录存放。
- 用户说"处理文献队列""现在连上校园网了"时：先运行 `check`，确认 `mode` 为 `campus`，再运行 `queue run`。

### 7. 收尾
- 报告：下载了几篇（按来源分）、还有几篇需要浏览器、几篇失败及原因、文件放在哪里。
- 需要时导出 BibTeX：
  ```
  python -I scripts/paperdl.py bib <dest>/manifest.json -o <dest>/references.bib
  ```

## 出版社差异与 API 配置
各出版社的通道、实测情况、URL 规律，以及 Elsevier/Wiley API 的申请和配置方法，见 `references/publishers.md`。遇到新出版社，或某个出版社的行为变了，读它；必要时更新它。

## 常见问题
- **下载的 PDF 只有 1 页**：通常是没有权限时返回的预览，脚本会判为失败。到校园网下重试，或走浏览器通道。
- **某个网站整批变成 `skipped`**：它在本次运行中触发了人机验证或限速，脚本已暂停访问它。不要调小间隔重试，改走浏览器通道。
- **WebVPN（网页版 VPN）**：它只改写浏览器里的网址，不改变脚本的 IP。脚本通道需要的是全局 VPN 客户端。
