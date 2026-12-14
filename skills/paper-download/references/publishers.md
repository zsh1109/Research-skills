# 出版社通道说明

> 2026-12-14 实测，分两次：先在校外网络，再在 TUM 校园网（LRZ）。脚本如实标明了身份，没有伪装成浏览器。出版社的行为会变：遇到和本表不同的情况，以实际为准，并更新本表。

## 1. 按 DOI 前缀选通道

| 出版社 | DOI 前缀 | 脚本在校园网下（TUM 实测） | 推荐通道 |
|---|---|---|---|
| Springer Nature（Nature 系列、NC、Scientific Reports） | 10.1038 | `nature.com/articles/<后缀>.pdf` 对脚本开放。**能不能下取决于学校订没订这本刊**：TUM 能下 Nature 正刊，但 Nature Energy 显示付费墙 | 脚本；未订阅的标为 `not_subscribed` |
| Springer、BMC | 10.1007、10.1186 | `link.springer.com/content/pdf/<doi>.pdf` 对脚本开放。测试的两本（Electrical Engineering、Energy Efficiency）在 TUM 网络下显示付费墙，按期刊而定 | 脚本；未订阅的标为 `not_subscribed` |
| IEEE Xplore | 10.1109 | **基本不行**：`stampPDF/getPDF.jsp?tp=&arnumber=<n>` 对订阅论文的脚本请求返回**空的 HTTP 202**，校内（TUM）、校外（家庭宽带）都一样，看不出有没有权限。原来 `check` 用的探针论文 7725528 是免费论文，在家里也能下，所以曾误报"campus"，已换成订阅论文 9294070。arnumber 改用 doi.org 的 handle 接口（`doi.org/api/handles/<doi>`）取得，不访问 IEEE | 浏览器窗口自动下载（校内校外都实测成功；校外在窗口里点 "Institutional Sign In" 登录一次） |
| MDPI、Frontiers、PLOS、Copernicus 等 OA 出版社 | 10.3390、10.3389、10.1371… | 可以：落地页里有 `citation_pdf_url` | 脚本 |
| Elsevier（ScienceDirect、Cell Press） | 10.1016 | **不行**：在校园网下网站照样对脚本返回 403。**这是反爬拦截，不是没订阅**。自动化浏览器也会被反复弹 "Are you a robot"，点了也过不去 | Elsevier API key（在校园 IP 下使用，全自动）；或者用 `assist`，在用户平时的浏览器里点下载 |
| Wiley（含 IET 期刊） | 10.1002、10.1111、10.1049 | 脚本：不行，Cloudflare 人机验证。**自动化浏览器窗口：可以**，实测在校园网下自动下载成功（IET GTD 2026、IET RPG 2020 都成功）。窗口里偶尔也会出现验证页，要用户在窗口里处理。**TUM 没订 IET Renewable Power Generation 2007 年的过刊**：pdfdirect 在自动化窗口和用户浏览器里都拿不到 PDF，用户浏览器显示 "Error" | 浏览器自动下载（默认）；或者 Wiley TDM token。过刊拿不到时换东南大学网络，或者 `skip` |
| ACS、Taylor & Francis、IOP、AIP、APS、Science | 10.1021、10.1080、10.1088、10.1063、10.1103、10.1126 | 未实测 | — | 脚本先试落地页；失败转浏览器 |
| 中国知网（CNKI）、万方 | 没有 DOI 或是国内 DOI | 不适用 | 东南大学校园网内可下 | 浏览器（CNKI 对批量下载限制极严，一次只下少量） |

**注意**：OpenAlex 经常能为付费论文找到合法的开源副本，比如作者放在大学仓库（eScholarship、arXiv 等）里的版本。所以每篇都先试开源通道，即使它是 Elsevier 或 IEEE 的论文。

## 2. 检测机构权限

`paperdl.py check` 会打开一篇 Nature Energy 订阅文章（10.1038/s41560-019-0356-8）的页面来判断：
- 页面出现 "Access through your institution" 或 "Buy this article"，说明当前**没有** IP 权限；
- 页面出现 "Access provided by …" 或 PDF 下载按钮，说明**有** IP 权限。

IP 所属网络的提示：
- **LRZ（Leibniz-Rechenzentrum，AS12816）**：慕尼黑科研网，也就是 TUM 校园网或 TUM VPN；
- **CERNET（AS4538）**：中国教育和科研计算机网，东南大学等国内高校；
- **商业宽带**（例如 1&1 Versatel、Telekom）：校外网络。

## 3. 机构登录（浏览器通道，由用户本人操作）

在出版社页面点 **"Access through your institution"** 或 **"Institutional login"**，然后：
- **TUM**：搜索 "Technical University of Munich" 或 "Technische Universität München"，跳到 TUM 的登录页，用 TUM ID 登录。
- **东南大学**：选 CARSI（中国高校身份联盟），再选"东南大学"，用统一身份认证登录。

登录状态一般会在浏览器里保留一段时间。Claude 只负责打开页面、提示该点哪里，**不输入任何账号和密码**。

**VPN**：
- **全局 VPN 客户端**会把电脑的出口 IP 换成学校的 IP，连上之后脚本通道就能用机构权限。
- **WebVPN**（网页版、改写网址的那种）只对浏览器有效，脚本用不了。
- 具体用哪个客户端、怎么连，以 TUM 和东南大学 IT 部门的说明为准。

## 4. 官方 TDM API（可选，提高脚本成功率）

两家的 API 都要求**请求来自订阅机构的 IP**，也就是校园网或全局 VPN。key 或 token 本身不提供权限，只是标识身份。申请需要用户本人注册账户、同意对方条款，Claude 不代办。

**Elsevier**（2026-12 核实的入口）
- 打开 dev.elsevier.com，点 "I want an API Key"，登录或注册 Elsevier 账号（建议用学校邮箱），创建一个 key（标签随意，例如 paper-download）。
- 门户页面写明：key 本身不带来内容权限，要配合机构订阅使用，所以要在校园网或 VPN 下用。
- 脚本调用：`https://api.elsevier.com/content/article/doi/<doi>?httpAccept=application/pdf`，请求头 `X-ELS-APIKey`。
- 校外使用需要机构 token（insttoken），要通过图书馆或 Elsevier 申请。有的话填 `X-ELS-Insttoken`。
- 权限检查接口：`/content/article/entitlement/doi/<doi>`。`check` 命令在配置了 key 时会自动调用。

**Wiley**（2026-12 核实的入口）
- 打开 onlinelibrary.wiley.com/library-info/resources/text-and-datamining，展开 "Get a Text and Data Mining Token"，用 Wiley 账号登录（没有就先注册），接受 click-through TDM 许可，页面就会显示 token。
- Wiley 说明：学术订阅用户可以免费对已订阅内容做非商业用途的 TDM。如果学校图书馆和 Wiley 另签了 TDM 协议，以学校协议为准。
- Wiley 另外提供一个官方的 Python TDM 客户端（pip 可装），本脚本直接调用同一个 API，不依赖它。
- 脚本调用：`https://api.wiley.com/onlinelibrary/tdm/v1/articles/<URL 编码的 doi>`，请求头 `Wiley-TDM-Client-Token`。

**录入（推荐）**：用户在自己的终端里运行下面的命令，粘贴密钥。输入不显示，只保存在本机：
```
python -I scripts/paperdl.py config set elsevier_api_key
python -I scripts/paperdl.py config set wiley_tdm_token
python -I scripts/paperdl.py config show      # 只显示是否已设置
```

**配置文件**：保存在 `~/.paper-download/config.json`（不要放进任何代码仓库）：
```json
{
  "elsevier_api_key": "<key>",
  "elsevier_insttoken": "<可选>",
  "wiley_tdm_token": "<token>",
  "openalex_mailto": "<可选：给 OpenAlex 的联系邮箱，可进入其礼貌请求池>"
}
```
也可以用同名的大写环境变量：`ELSEVIER_API_KEY`、`ELSEVIER_INSTTOKEN`、`WILEY_TDM_TOKEN`、`OPENALEX_MAILTO`。

## 5. 浏览器通道实测（2026-12-14，TUM 校园网）

| 浏览器 | Wiley | Elsevier | 说明 |
|---|---|---|---|
| 工具自动控制的 Chrome（Playwright，专用配置目录） | ✅ 自动下载 | ❌ 反复弹 "Are you a robot"，用户点了也过不去 | 这是 `get` 的默认浏览器通道。窗口里的登录状态会保留在 `~/.paper-download/browser-profile` |
| 用户平时的浏览器（`assist` 打开） | ✅ 打开 PDF 地址即下载，0 次点击 | ✅ **每篇点一次 "View PDF"**（浏览器设为"直接下载 PDF"时）。不带页面授权参数的 PDF 直链会被拒绝（"There was a problem providing the content"）。PDF 标签页可能先停在 Cloudflare 的 "Security verification" 页，**只有切到前台才会通过**（见下） | 工具在任务文件夹、"下载"、桌面等位置自动认领、归档 |
| Claude 桌面应用的内置浏览器 | 页面能看、能识别机构权限，但**不能保存下载** | 会弹验证码 | 不适合作为下载通道 |

**原则**：自动化浏览器被拦截时，换成用户本人的浏览器，或者出版社的官方 API。不要用伪装、隐身插件等反检测手段。

### ScienceDirect 的安全验证页（2026-12-14，TUM 校园网，用户自己的 Chrome）

`assist` 一次打开 5 篇 Elsevier 文章页，用户在每页点 "View PDF"。结果 2 篇直接下好，另外 3 篇的 PDF 标签页（`pdf.sciencedirectassets.com/.../cfts/init`）停在 "Request Verification: In Progress"。用户逐个切到这些标签页后，验证几秒内通过，PDF 自动下载。

- 原因：Cloudflare 的验证在后台标签页里不运行或很慢。
- 做法：每篇点完 "View PDF" 后停在新标签页，等下载开始再去下一篇；已经卡住的，切到那个标签页等它通过，还不行就点 "try accessing the content again"。
- 副作用：已经下好的论文，验证页晚一步通过后又会下一份重复的 PDF。`assist` 会把它移到任务文件夹的 `_duplicates/`。

### 校外不连 VPN：每个出版社登录一次（2026-12-14，家庭宽带）

8 篇论文（IEEE 3、Wiley 1、Elsevier 3、MDPI 1），不连 VPN：
- 工具窗口：用户在 Wiley 页面用 TUM 账号登录后，Wiley 论文直接下载；IEEE 期刊论文在同一窗口里也下好了；
- IEEE 会议论文（EEM 2023）第一次失败，原因是那时 IEEE 还没登录；登录后用 `queue run` 在工具窗口里重试，成功了。这次改动后，工具会在登录后自动重试；
- Elsevier 在用户自己的 Chrome 里：先 "Access through your institution" 登录，再点 "View PDF"，3 篇都成功。

由此定下的流程：按出版社分组，第一篇拿不到时请用户登录**一次**，在后台标签页重试直到能下，然后在同一个窗口里下完这个出版社的其余论文。登录之前失败的论文再试一次。旧版本每 15 秒刷新一次用户正在登录的页面，会打断登录，现在不会了。

### 工具自己的浏览器窗口被挡住

2026-12-14，工具的 Chrome 窗口开在主屏幕上，但被其他窗口挡住，用户找不到它，Wiley 验证页的 180 秒等待因此超时。现在出现验证页或登录页时，工具会把窗口提到最前面（会先恢复最小化的窗口）、让任务栏图标闪烁并响一声，每分钟提醒一次。

## 6. 浏览器下载后的文件识别

`organize` 按以下顺序认领"下载"文件夹里新出现的 PDF：
1. 文件名里包含 DOI 后缀，例如 Nature 的 `s41560-019-0356-8.pdf`；
2. PDF 前两页的文字里包含 DOI（需要 PyMuPDF）；
3. PDF 前两页的文字里包含论文标题（需要 PyMuPDF）。

Elsevier 的 `1-s2.0-S…-main.pdf`、IEEE 的 `Title_of_paper.pdf` 这类文件名里没有 DOI，靠第 2、3 步识别，所以建议安装 PyMuPDF。
