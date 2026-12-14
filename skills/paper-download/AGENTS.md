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
- **找解释器**：系统 PATH 上常常没有 `python`，基础环境里也未必装了 Playwright。先直接读 `~/.paper-download/config.json`（不需要 Python），找到 `download_root`。那个文件夹里的 AGENTS.md 一般记着本机装好依赖的解释器路径。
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
- **Excel/CSV 清单（.xlsx/.csv/.tsv）直接交给 `get`**，不用自己解析：每行取任意单元格里的 DOI，没有 DOI 时取"题名/title"列；状态列写着"已下载/downloaded"的行会跳过。工具会打印"list …: N paper(s)"，核对篇数和用户的清单一致。
  - **xlsx 默认只读第一个工作表**。用户的工作簿常常还有"已有全文"之类的表，里面的论文已经下过了（2026-12-14 实测：第一表 8 篇要下，第三表 14 篇已有）。工具会列出没读的表和各表的 DOI 行数；确实要读别的表时，用 `--sheet "<表名>"` 或 `--sheet all`。
- **用户给的文件路径不存在时**（2026-12-14 实测：用户记错了文件夹），工具会报 `input file not found`，不会把路径当标题去检索。这时按文件名在用户目录（包括 OneDrive）里搜索：
  - 只找到一个同名文件，且内容和用户描述的主题对得上，就用它，并在汇报时说明实际用的是哪个路径；
  - 找到多个或对不上时，先问用户。
- 拟一个 **2–5 个英文单词的主题**，概括这批论文，例如 `ev smart charging`、`grid resilience hurricanes`。它会成为文件夹名的一部分。
- 用户说了下载位置就用 `--root`；没说就用配置里的 `download_root`。

### 2. 一条命令完成下载
```
python -I scripts/paperdl.py get <输入...> --topic "<英文主题>"
```
- 这条命令会建立 `<download_root>/<今天日期>-<主题>/`，然后：解析 DOI → 开源 → 脚本直连 → 官方 API → 浏览器窗口自动下载 → 生成报告。
- **运行前先告诉用户**：中途会弹出一个**单独的** Chrome 窗口，它是工具自己的窗口，和用户平时用的 Chrome 分开；出现验证页或登录页时需要用户在那个窗口里处理。
- **校外（不连 VPN）也能下：每个出版社只登录一次。** 用户校外通常不连 VPN，而是在出版社页面上用机构账号登录（2026-12-14 用户明确说明）。浏览器窗口的流程是：
  - 按出版社分组处理（IEEE、Wiley、Springer Nature……），同一出版社的论文连在一起下载；
  - 某个出版社的第一篇拿不到时（校外，或页面出现登录入口），工具把窗口提到最前面，输出 `please sign in ONCE in the browser window titled '…'`，请用户点 "Institutional Sign In" / "Access through your institution"，选自己的学校登录；
  - 用户登录时，工具在**后台标签页**里每 15 秒重试，不会把用户正在登录的页面刷新掉；登录生效后输出 `signed in: access works`，接着在**同一个已登录的窗口**里下载这个出版社的其余论文，不再要求登录；
  - 登录之前失败的论文会在登录后**再试一次**（2026-12-14 实测：IEEE 会议论文 N02 在登录前失败，登录后重试成功）；
  - 学校的统一身份认证（例如 TUM 的单点登录）登录一次后会记住，后面的出版社通常只需要点选学校，不用再输密码。登录状态保存在 `~/.paper-download/browser-profile`，下次运行仍然有效；
  - 在校园网下（LRZ、CERNET），只有页面明确出现登录入口时才请用户登录。
- 窗口里出现**验证页**时：
  - 工具会把窗口提到最前面、让任务栏图标闪烁并响一声，每分钟提醒一次。输出里会有 `please handle it in the browser window titled '…'`；
  - 看到这行（或 `please sign in ONCE`）就马上告诉用户，并说出窗口标题；
  - 工具默认等 300 秒，可以用 `--human-wait` 调整。超时的论文会转成 `needs_manual`，之后用 `assist` 补；
  - 你自己不要去点验证，也不要替用户登录。
- 有浏览器步骤时命令可能运行好几分钟。给足超时时间（例如 10 分钟），或者放到后台运行。不要因为它在等用户就把它杀掉。
- 输出是逐行实时写出的。放到后台运行时，用户问进度，就读输出文件里的最新几行。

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
  - **校外时同样只登录一次**：每个出版社先只打开第一篇，输出 `sign in ONCE in this first … tab`。用户在这一页用机构账号登录并下载后，工具再打开这个出版社的其余论文，这些页面打开时已经是登录状态。第一篇迟迟没到时，等 `--login-wait`（默认 300 秒）后照样打开其余论文。在校园网下一次全部打开。
  - 注意：工具自己的窗口和用户平时的浏览器是两套登录状态。在工具窗口里登录过，不代表用户自己的 Chrome 也登录了。所以能在工具窗口里下的（IEEE、Wiley 等），优先用 `queue run` 在工具窗口里重试，不要转到 `assist`。
  - **Elsevier 每篇必须点一次**：它的 PDF 链接必须带着文章页里临时生成的授权参数。直接打开不带参数的 PDF 链接会报错 "There was a problem providing the content"（已实测）。要做到 0 次点击，只能用 Elsevier API key。
  - 默认用系统默认浏览器打开。用户想固定用某个浏览器时，运行 `config set assist_browser chrome`（或 `edge`、`firefox`）。设置"直接下载 PDF"的必须是同一个浏览器。
  - 工具同时盯着任务文件夹、"下载"、桌面和浏览器设置里的默认下载目录。用户存到哪里都行，PDF 一出现就自动改名、归档。默认等 15 分钟。
  - **每归档一篇，就立刻更新 manifest、队列和报告**。中途停掉 `assist` 不会留下过期的状态。
  - **ScienceDirect 的安全验证页**（2026-12-14 实测，5 篇里有 3 篇卡在这一步）：点 "View PDF" 后，新标签页可能先显示 "Security verification" 或 "Request Verification: In Progress"。这个验证**只有标签页在前台时才会跑完**。运行 `assist` 前先告诉用户：
    - 每篇点完 "View PDF" 后，停在新标签页上，等下载开始再去下一篇；
    - 如果有标签页停在验证页，切过去等它通过；一直卡住就点页面上的 "try accessing the content again"。
  - 每 3 分钟输出一次 `still waiting for …`，列出还没收到的论文，看到就转告用户。
  - 同一篇论文重复下载的 PDF（例如验证页晚一步通过，又下了一份）会被移到任务文件夹的 `_duplicates/`，不会留在"下载"里。报告里会提一句，用户可以删掉。
  - 用户说"我点了，你看看"时：先看任务文件夹和输出，说清楚还差哪几篇；再问用户那几个标签页显示什么。如果有只读截图的工具（例如 computer-use 的 read 级权限），征得用户同意后可以截一张用户浏览器的图来判断。
  - **要做到每篇只点一次**，用户的浏览器需要设置成"直接下载 PDF"，而不是在浏览器里打开 PDF。`assist` 会检查这一点，没设置时会输出 `TIP:` 提示。把这条提示转告用户，请用户自己改一次设置：
    - Chrome：在 `chrome://settings/content/pdfDocuments` 选 "Download PDFs"；
    - Edge：在 `edge://settings/content/pdfDocuments` 打开 "Always download PDF files"。
  - 如果浏览器每次都问"保存到哪里"，也建议用户关掉这个选项。
  - 不要替用户去改浏览器设置。
- **以后全自动**：用户申请 Elsevier API key（dev.elsevier.com，免费），然后在**用户自己的终端**里运行 `paperdl.py config set elsevier_api_key`，把 key 粘贴进去。配好后，在校园网或 VPN 下 Elsevier 也能全自动下载。

### 5. 队列、放弃、重新整理
- `queue list`：查看还欠哪些论文。
- `queue run`：在校园网或 VPN 下补齐，每篇放回它原来的文件夹。已经下好的条目会先被剔除。
- `queue prune`：只剔除已经下好的条目，不下载。
- 用户说"处理文献队列""我连上校园网了"时：先运行 `check`，再运行 `queue run`。
- **用户不要某篇了**（例如两所学校都没订）：运行 `skip "<文件夹>" <DOI> --reason "未订阅"`。论文会在报告里标为 `skipped`，并移出队列。用户只说"不用管它"时，至少把它移出队列（`queue remove <DOI>`）。
- **任务文件夹的状态看起来不对时**（例如之前的命令被中途停掉）：运行 `report "<文件夹>"`。它按下载日志修正 manifest、清理队列、重写报告。汇报前以它的结果为准。
- **用户把任务文件夹移走了**（用户习惯把下好的文件夹挪进项目文件夹，2026-12-14 实测）：对新位置运行 `report "<新位置>"`。它会把 manifest 里的文件路径和队列里的目标文件夹改到新位置。工具找不到记录的路径时，也会按文件名在文件夹当前位置里找。
- 汇报前可以抽查 PDF：用 PyMuPDF 打开，看页数，并确认前两页里有论文标题。2026-12-14 那批 14 篇全部对得上。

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
| `skipped` | 用户决定不要（`skip` 命令） | — |

## 命令速查

| 命令 | 作用 |
|---|---|
| `get <输入...> --topic "<主题>" [--root DIR] [--sheet NAME\|all]` | 一条命令完成全部下载（最常用）。输入可以是 DOI、标题、.bib/.ris/.txt，或 .xlsx/.csv 清单（xlsx 默认读第一个表） |
| `assist "<文件夹>" [--login-wait 秒]` | 在用户自己的浏览器里打开待下论文，自动归档用户下载的 PDF；校外每个出版社先开一篇供登录 |
| `report "<文件夹>"` | 按下载日志修正 manifest、清理队列、重写报告 |
| `skip "<文件夹>" <DOI...> --reason "<原因>"` | 用户不要的论文：标为 skipped，移出队列 |
| `check` | 检测当前网络和各出版社的权限。IEEE 对脚本常返回空的 HTTP 202，这时显示"未知"（null），不代表没权限；校内校外以 `network_hint` 为准 |
| `queue list` / `queue run` / `queue prune` | 查看、补齐待下载队列；剔除已下好的条目 |
| `config show` / `config set <key> [value]` | 设置：`download_root`、`browser_channel`（chrome 或 msedge），以及密钥（隐藏输入） |
| `resolve`、`fetch`、`organize`、`bib` | 分步命令：解析、只用脚本下载、归档手动下载的文件、导出 BibTeX |

各出版社的差异、官方 API 的申请方法：见 `references/publishers.md`。
