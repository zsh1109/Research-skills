# research-skills

科研相关的 Claude skills 合集。

## 目录结构

```
skills/
  <skill-name>/
    SKILL.md        # 必需：YAML frontmatter（name, description）+ 使用说明
    scripts/        # 可选：辅助脚本
    references/     # 可选：参考资料
    assets/         # 可选：模板等资源
```

## 新增一个 skill

1. 在 `skills/` 下新建以 skill 名命名的文件夹（小写、连字符分隔）。
2. 编写 `SKILL.md`，开头写 frontmatter：

   ```markdown
   ---
   name: my-skill
   description: 这个 skill 做什么、什么时候触发。
   ---
   ```
3. 在下方的索引里登记。

## Skill 索引

| Skill | 用途 |
|-------|------|
| [response-letter-scaffold](skills/response-letter-scaffold/) | 根据审稿意见生成 Word 版回复信框架（逐字转录、核对条数、回复处留空） |
| [response-letter-fill](skills/response-letter-fill/) | 根据修改稿自动填写回复信：识别修改标记、对应到每条意见、撰写回复并插入原文摘录、最后做一致性检查 |
| [paper-download](skills/paper-download/) | 用有权使用的渠道下载论文全文（开源副本、校园网/VPN 机构权限、官方 API、浏览器机构登录），自动命名归档，拿不到的进队列等回校园网补齐 |

---

## response-letter-scaffold

**作用**：收到审稿意见（decision letter）后，一键生成 Word 版回复信框架。它把编辑和每位审稿人的每条意见**逐字**转录进固定格式（`Comment#n` / `Responses to Comment#n`），回复处留空，不写任何回复内容。

**特点**：
- 只需要审稿意见本身，稿件号和题目会从邮件里自动提取
- 先独立统计每位审稿人的意见条数，生成时再核对一遍，条数不符就直接报错，防止漏掉或合并意见
- 格式（Times New Roman、A4、页眉页码、标题样式）全部来自 `assets/template.docx`，要换版式替换这个模板即可

**适用范围**：
- 期刊投稿的大修/小修回复信，支持 IEEE（ScholarOne）、IET、Elsevier（Editorial Manager）、Springer/Nature、MDPI 等常见审稿意见格式
- 输入可以是粘贴的文本、txt/md、docx、pdf、eml 或网页复制的 HTML
- 能处理 Major/Minor 分组重新编号、无编号长段落、只有一句话的审稿人、多位编辑等情况

**不做的事**：不写回复、不贴修改稿内容。框架生成后，可以手动填写，或用配套的 `response-letter-fill` 根据修改稿自动填写。

**依赖**：Python 3.9+、`python-docx`；可选 LibreOffice 用于预览。

---

## response-letter-fill

**作用**：接在 `response-letter-scaffold` 之后，根据**修改稿**把回复信填完整。它会自动找出修改稿里标记过的改动，判断每处改动回应的是哪条意见，按作者的写作风格撰写 Responses，再插入 `Revision k: (in Section X)` 原文摘录，最后检查整封信的一致性。

**特点**：
- 自动识别修改标记：蓝/红字、高亮、底纹、Word 修订模式，或 LaTeX 的 `\textcolor`、`\hl`、latexdiff 宏；识别不准时可以手动指定
- 摘录直接从稿件 XML 复制，斜体、上下标、公式（OMML/MathType）、图片和表格都能保留
- 章节编号按 Word 实际显示的方式识别，支持 IEEE 的 `III.B` 和 Elsevier/IET/Springer 的 `3.2`
- 回复写法遵循 `references/style-guide.md`：先致谢并说明改了什么，再用 "Specifically, …" 指出具体章节、表格和图
- 不编造修改：某条意见找不到对应改动时，会如实回复并加上黄色高亮的 `[[CHECK: …]]` 提醒作者确认
- `check_letter.py` 会检查意见/回复编号、Revision 编号、引用的章节和图表是否存在、摘录是否与修改稿逐字一致；它也能单独用来检查手写的回复信

**适用范围**：
- 已经有回复信框架（scaffold 生成的，或手写的同格式回复信），并且有带修改标记的修改稿
- 修改稿支持 `.docx` 和 LaTeX 项目（建议先编译一次生成 `.aux`，引用和交叉引用才能显示成编号）；只有 PDF 时需要提供源文件
- 不需要原始稿件，修改标记本身就说明了改了哪里

**依赖**：Python 3.9+、`python-docx`、`lxml`；可选 LibreOffice 用于预览。

## 两个 skill 的配合

```
审稿意见 ──> response-letter-scaffold ──> 回复信框架.docx
                                              │
修改稿（带标记）───────────> response-letter-fill ──> 填好的回复信.docx
```

---

## paper-download

**作用**：给它 DOI、标题、.bib/.ris 文件或参考文献列表，它会按"开源副本 → 校园网直连 → 官方 API → 浏览器"的顺序下载全文 PDF，按"第一作者_年份_标题.pdf"命名并存入你指定的文件夹，每篇都记日志。暂时拿不到的论文进入跨会话的队列，下次连上校园网时一句"处理文献队列"就能补齐。

**特点**：
- 先自动检测当前网络有没有机构权限（校园网、全局 VPN 还是校外）
- 优先找合法的开源副本：OpenAlex 经常能为付费论文找到作者存放在机构仓库里的版本
- Springer Nature、MDPI 等对脚本友好的出版社直接下载；IEEE 在校园网或 VPN 下也能用脚本直接下（已在 TUM 实测）
- Elsevier、Wiley 的网站即使在校园网下也拦截脚本，改走它们给订阅机构的官方 API（Elsevier API key、Wiley TDM token，由用户本人免费申请，在校园 IP 下使用）；密钥用 `config set` 隐藏输入，只保存在本机
- 区分"被拦截"和"本校没订这本刊"：没订的提示换另一所学校的网络或走馆际互借
- 其余情况转到浏览器通道：在你自己的浏览器里下载（机构登录、人机验证都由你本人完成），然后由 `organize` 从"下载"文件夹里按 DOI 或标题认领、改名、归档
- 检查下载结果确实是 PDF（不是登录页或单页预览）；按 DOI 去重；可以导出 BibTeX

**边界**：只走合法渠道，不用影子图书馆；不绕过人机验证；不代输密码；请求限速（同一网站间隔 5 秒以上，单批默认最多 30 篇），以免触发出版社封禁学校的 IP。

**适用范围**：本地 Claude Code 会话。只有在你电脑上运行的脚本才带着校园网或 VPN 的 IP，云端会话只能拿到开源文献。

**依赖**：Python 3.9+（只用标准库）；可选 PyMuPDF，用于校验页数和识别浏览器下载的文件。
