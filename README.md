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
| [ieee-trans-writing](skills/ieee-trans-writing/) | 按作者的行文习惯撰写、返修和评审 IEEE Transactions 英文论文，Codex、Claude、Gemini 通用 |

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

**作用**：一条命令 `get` 完成全部下载。给它 DOI、标题、.bib/.ris 文件或参考文献列表，它会：
1. 新建一个 `日期-英文主题` 文件夹；
2. 按"开源副本 → 校园网直连 → 官方 API → 自动操作的浏览器窗口"的顺序下载全文 PDF；
3. 按"第一作者_年份_标题.pdf"命名，生成 `report.md`、`references.bib` 和日志。

暂时拿不到的论文进入跨会话的队列，连上校园网后一句"处理文献队列"就能补齐。

**通用**：说明文件分为 `AGENTS.md`（通用）、`SKILL.md`（Claude Code）、`GEMINI.md`（Gemini CLI），所以 Claude、GPT（Codex 等）、Gemini 都能用。

**特点**：
- 先检测当前网络和各出版社的权限（校园网、VPN 还是校外；同一所学校对不同期刊的订阅也不同）
- 优先找合法的开源副本：OpenAlex 经常能为付费论文找到作者存放在机构仓库里的版本
- Springer Nature、MDPI 和 IEEE（在校园网或 VPN 下）用脚本直接下载
- Wiley 这类拦截脚本的网站，由工具打开一个可见的 Chrome 窗口自动下载。遇到登录或验证页就暂停，等你在窗口里完成
- Elsevier 连自动化浏览器也拦截：用 `assist` 在你平时的浏览器里打开文章页，你点下载，工具自动归档；或者配置 Elsevier API key，之后全自动
- 区分"被拦截"和"本校没订这本刊"：没订的提示换另一所学校的网络或走馆际互借
- 检查下载结果确实是 PDF（不是登录页或单页预览）；按 DOI 去重

**边界**：
- 只走合法渠道，不用影子图书馆；
- 不绕过人机验证，也不用反检测手段；
- 不代输密码，密钥用隐藏输入，只保存在本机；
- 请求限速（同一网站间隔 5 秒以上，单批默认最多 30 篇），以免触发出版社封禁学校的 IP。

**适用范围**：运行在你自己电脑上的 AI 会话。只有本机发出的请求才带着校园网或 VPN 的 IP，云端会话只能拿到开源文献。

**依赖**：Python 3.9+；推荐 `pip install playwright pymupdf`，用于浏览器通道和 PDF 校验；需要已安装 Chrome 或 Edge。

---

## ieee-trans-writing

**作用**：撰写、润色、返修和评审 IEEE Transactions 英文论文（电力、能源、建模、优化、控制等方向）。规则来自作者已发表的论文、批注和逐句手改，重点是减少生僻、拗口和有 AI 味的表达。

**内容**：
- `SKILL.md`：动笔前要确定的事、12 条写作规则、按任务选读的参考文件
- `references/`：行文习惯、各章节写法、建模与公式、算例分析、改写对照、返修流程、交叉评审、Word 与 IEEE 体例
- `scripts/check_text.py`：检查术语、缩写、单位、英美拼写和句式是否一致，支持 `.docx`、`.tex`、`.md`、`.txt`
- `scripts/inspect_docx.py`：查看 Word 里的公式、修订、批注和交叉引用，并能核对“拒绝全部修订后是否等于原稿”

**通用**：同一个文件夹可用于三端，不依赖某个平台的专有工具。

| 平台 | 安装位置或方式 | 调用 |
|------|----------------|------|
| Codex | `~/.codex/skills/` 或 `~/.agents/skills/` | `$ieee-trans-writing` |
| Claude Code | `~/.claude/skills/` | `/ieee-trans-writing` |
| Gemini CLI | `~/.gemini/skills/`，然后 `/skills reload` | 在对话中说明使用该 skill |
| Gemini 网页版 | 上传 zip，`SKILL.md` 放在 zip 根目录 | 输入 `/` 或 `@` 选择 |
| claude.ai | 上传 zip，zip 根目录是 `ieee-trans-writing` 文件夹 | 自动触发或点名使用 |

**边界**：
- 不编造文献、数据或其他模型的评审意见
- 不覆盖作者原稿，未发表的稿件只发给作者同意的渠道
- 回复信由 `response-letter-scaffold` 和 `response-letter-fill` 完成，这个 skill 负责改稿件

**依赖**：写作部分无依赖；两个检查脚本需要 Python 3.9+，不需要第三方库。
