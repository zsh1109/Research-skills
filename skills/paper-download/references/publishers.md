# 出版社通道说明

> 2026-12-14 在校外网络实测（脚本标明了身份，没有伪装成浏览器）。出版社的行为会变：遇到和本表不同的情况，以实际为准，并更新本表。

## 1. 按 DOI 前缀选通道

| 出版社 | DOI 前缀 | 脚本直连 | 有校园 IP 时 | 推荐通道 |
|---|---|---|---|---|
| Springer Nature（Nature 系列、NC、Scientific Reports） | 10.1038 | **可以**：`nature.com/articles/<后缀>.pdf` 实测能返回 PDF | 订阅文章也能直接下 | 脚本 |
| Springer、BMC | 10.1007、10.1186 | 可以：`link.springer.com/content/pdf/<doi>.pdf` | 同上 | 脚本 |
| MDPI、Frontiers、PLOS、Copernicus 等 OA 出版社 | 10.3390、10.3389、10.1371… | 可以：落地页里有 `citation_pdf_url` | — | 脚本 |
| Elsevier（ScienceDirect、Cell Press） | 10.1016 | **不行**：网站对脚本返回 403 | 网站仍拦脚本 | 有 API key 时走 Elsevier API（需要校园 IP）；否则走浏览器 |
| Wiley（含 IET 期刊） | 10.1002、10.1111、10.1049 | **不行**：Cloudflare 人机验证 | 网站仍拦脚本 | 有 TDM token 时走 Wiley TDM API（需要校园 IP）；否则走浏览器 |
| IEEE Xplore | 10.1109 | **不行**：页面靠 JS 渲染 | 浏览器里直接可下 | 浏览器 |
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

**Elsevier**
- 在 Elsevier Developer Portal（dev.elsevier.com）用学校邮箱注册，申请 API key。
- 脚本调用：`https://api.elsevier.com/content/article/doi/<doi>?httpAccept=application/pdf`，请求头 `X-ELS-APIKey`。
- 校外使用需要机构 token（insttoken），要通过图书馆或 Elsevier 申请。有的话填 `X-ELS-Insttoken`。
- 权限检查接口：`/content/article/entitlement/doi/<doi>`。`check` 命令在配置了 key 时会自动调用。

**Wiley**
- 登录 Wiley Online Library 账户，在 Text and Data Mining 页面同意条款，获取 TDM token。
- 脚本调用：`https://api.wiley.com/onlinelibrary/tdm/v1/articles/<URL 编码的 doi>`，请求头 `Wiley-TDM-Client-Token`。

**配置**：写在 `~/.paper-download/config.json`（不要放进任何代码仓库）：
```json
{
  "elsevier_api_key": "<key>",
  "elsevier_insttoken": "<可选>",
  "wiley_tdm_token": "<token>",
  "openalex_mailto": "<可选：给 OpenAlex 的联系邮箱，可进入其礼貌请求池>"
}
```
也可以用同名的大写环境变量：`ELSEVIER_API_KEY`、`ELSEVIER_INSTTOKEN`、`WILEY_TDM_TOKEN`、`OPENALEX_MAILTO`。

## 5. 浏览器下载后的文件识别

`organize` 按以下顺序认领"下载"文件夹里新出现的 PDF：
1. 文件名里包含 DOI 后缀，例如 Nature 的 `s41560-019-0356-8.pdf`；
2. PDF 前两页的文字里包含 DOI（需要 PyMuPDF）；
3. PDF 前两页的文字里包含论文标题（需要 PyMuPDF）。

Elsevier 的 `1-s2.0-S…-main.pdf`、IEEE 的 `Title_of_paper.pdf` 这类文件名里没有 DOI，靠第 2、3 步识别，所以建议安装 PyMuPDF。
