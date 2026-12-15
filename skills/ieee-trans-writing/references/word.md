# Word 原稿保护与 IEEE 格式

## 保护作者的稿件

1. 先确认底稿。按保存时间和文件名找到作者指定的版本，读正文、批注、修订记录和正文中的中文提示。分清作者、合作者和 AI 的批注。
2. 只在副本上修改。文件名写明版本，例如 *稿件号 + R2*。作者的原件和上一版都保留。
3. 写回前再比对一次源文件的修改时间。作者期间保存过新版本时，先合并作者的改动。
4. 只改目标段落，不用纯文本重建整段。保留样式、可编辑公式、交叉引用域、书签、脚注、分节和图表。
5. 作者要求在对话框里看时，给可读的英文和渲染后的公式，不写文件。

## 修订模式

- 改动用 Word 的修订功能记录，作者名按约定填写。相邻的零碎改动合并成一处，方便阅读。
- 改完检查三项：
  - 拒绝全部修订后，文字与原稿一致。原稿不含修订时可运行 `inspect_docx.py 新稿.docx --original 原稿.docx`。
  - 接受全部修订后，通读改过的段落，看有没有断句、重复的词和丢失的定义。
  - 交叉引用显示的编号与实际指向一致。
- 批注所附的文字被整段删除时，接受修订后批注会失去位置，先把它移到保留的文字上。
- 逐条回复批注，写明怎样改的。

## 版面

- 图题在图下方，表题在表上方。标题与表格设“与下段同页”，表格各行设“不允许跨页断行”。
- 检查公式与句末标点之间的空格、跨栏截断、图表重叠和半栏空白。
- 公式使用 Word 可编辑公式（OMML）或作者现有的公式编辑器，编号右对齐。新增或删除公式后核对后文的全部引用。
- LaTeX 稿保留原有的宏和标签。
- 用 Word 或 LibreOffice 导出 PDF 逐页看过，才能说版面没有问题。改动集中的页和表格所在页必看。

## 交叉引用

沿用稿件现有的做法。需要新建时：

- 参考文献用编号列表 `[%1]`，正文用 `REF _Ref… \r \h` 引用编号。
- 图号用 `SEQ Fig. \* ARABIC`，表号用 `SEQ Table \* ROMAN`。书签包含标签和编号，正文用 `REF _Ref… \h`。子图编号 (a) 放在域外。
- 手打的域代码不会自动更新，插入后要更新并验证。
- 作者手动插入新文献后，检查后面所有编号是否顺延。

## IEEE 体例

以下内容于 2026 年 12 月 15 日核对。期刊规定会变，投稿前打开链接再查一次。非 PES 期刊查该刊自己的作者须知。

| 项目 | 规定 | 来源 |
| --- | --- | --- |
| 摘要 | 150–200 词，不含公式、图、表、参考文献 | [PES Part 4a](https://ieee-pes.org/publications/authors-kit/preparation-of-a-formatted-technical-work/) |
| Index Terms | 最多 10 个，按字母顺序 | 同上 |
| 正文引文 | 用 *[3]*，不写 *Ref. [3]* 或 *reference [3]*。句首可写 *Reference [3] shows …* | 同上 |
| 图 | 始终写 *Fig. 1*，句首也不写全称。坐标轴写量的名称和单位，如 *Magnetization (kA/m)* | 同上 |
| 篇幅 | PES Transactions 初次投稿不超过 10 页，超过会直接退回。修改后重审的稿件可以超过 10 页。终稿超过 12 页收超页费 | [PES Part 2](https://ieee-pes.org/publications/authors-kit/preparation-and-submission-of-transactions-papers/) |
| 文章号与会议 | *vol. x, no. x, Art. no. xxx*；会议论文用 *in Proc. …* | [IEEE Editorial Style Manual 页面](https://journals.ieeeauthorcenter.ieee.org/your-role-in-article-production/ieee-editorial-style-manual/)中的 Reference Guide |
| 作者列表 | PES Part 4a 要求列出全部作者，IEEE Reference Guide 允许超过六位时用 *et al.*。按目标期刊选择一种 | 两处不同 |

作者的审阅稿常用 *Ref. [n]* 或 *Reference [n]* 作主语。修改过程中保持不变，投 PES 期刊前提醒作者统一改成上表写法。作者在某篇稿件里已经定下的写法（例如会议条目不写 *in*）在该稿内照办，并提醒与 IEEE 体例的差别。

## AI 使用披露

[IEEE 的投稿政策](https://journals.ieeeauthorcenter.ieee.org/become-an-ieee-journal-author/publishing-ethics/guidelines-and-policies/submission-and-peer-review-policies/)要求在致谢中披露 AI 生成的文字、图、图像和代码，写明使用的系统和涉及的部分。仅用于编辑和语法润色的，一般不在要求之内，但建议披露。PES Part 2 也要求披露 AI 生成的文字，并且没有单独写明润色例外。

本 Skill 会参与成段起草，所以投稿前要提醒作者按目标期刊的规定处理披露。具体措辞由作者决定，不代作者声明没有使用 AI。

## 本地检查脚本

两个脚本都只读文件，不联网，需要 Python 3.9+，没有第三方依赖。系统找不到 `python` 时，依次试 `python3`、`py -3`，再看用户主目录下的 `miniconda3/python.exe`、`anaconda3/python.exe`、`miniconda3/bin/python`，以及 `.cache/codex-runtimes` 里 Codex 自带的 `python.exe`。找到后用完整路径运行。

~~~text
python scripts/inspect_docx.py draft.docx                        公式、修订、批注、书签和域的概况
python scripts/inspect_docx.py draft.docx --comments             同时列出批注和所附文字
python scripts/inspect_docx.py new.docx --original old.docx      核对拒绝全部修订后是否等于原稿
python scripts/check_text.py draft.docx                          术语、缩写、拼写、句式的一致性初筛
python scripts/check_text.py draft.tex --json                    输出 JSON，也支持 .md 和 .txt
~~~

结果是待核对的线索，不是错误清单。作者写法有理由时保留。批注内容可能含未发表信息，不要把输出发到外部。
