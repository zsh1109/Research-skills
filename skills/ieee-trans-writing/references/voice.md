# 作者的行文习惯

依据是作者 2021–2026 年发表的英文论文、近期稿件中的 Word 批注，以及作者对 AI 初稿的逐句手改。三者不一致时，以最近的手改为准。下面的示例换成了通用主题，不含未发表内容。

## 作者怎样改 AI 写的句子

| AI 初稿常见写法 | 作者改成 | 规则 |
| --- | --- | --- |
| voltage violations may still occur *elsewhere* | voltage violations may still occur *in the downstream feeders* | 地点和对象说全 |
| the power that a microgrid *draws* | the power that a microgrid *imports* | 用领域内的固定动词 |
| inverter ratings *may* restrict voltage support | inverter ratings *can* restrict voltage support | 客观存在的能力用 can，不确定的推断才用 may |
| characterize *how* delays *affect* voltage control | characterize *the impact of* delays *on* voltage control | 用名词结构代替 how 从句 |
| to *reduce the number of* calculations | to *avoid unnecessary* calculations | 直接说出方法的好处 |
| the method X, which is fast, accurate and … (整句铺陈) | *A novel index, X, is introduced to quantify …* | 先说提出了什么，再说用来做什么 |
| The reserve requirement, *in turn*, depends on … | …, *and also* on … | 能并列就并列，少用书面插入语 |
| A component may *therefore* limit … | *Consequently, a* component may limit … | 因果词放句首 |
| *By skipping samples whose errors could not exceed the tolerance, the method also reduced computation time.* | *…, with significantly improved computational efficiency.* | 结论中的机理解释压成半句 |
| …, and the models are then updated offline *with logging and periodic review* | …, and the models are then updated offline | 删掉句尾的附加成分 |
| …, *since* operators may have limited time | … *because* operators may have limited time | 说明原因用 because |
| the priority levels *defined in Fig. 2* (前文已指过) | 删去 | 不重复指向同一张图 |
| errors above the threshold [Fig. 5(c)] | errors above the threshold, *as shown in Fig. 5(c)* | 图号写进句子 |
| surrogate modelling is a *natural choice* | surrogate modelling is a *feasible approach because it replaces …* | 说出为什么合适 |

作者还常把内容相连的短段合并成一段，把太长的一句拆成两句。

## 作者标为生僻、拗口或有 AI 味的写法

**普通词用在不常见的意思上。** 例如 *each sum runs over the buses*、*N independent draws*、*carry a gap*、*a positive flow leaves bus a*、*power flows into branch ij*、*immediately downstream*、*recovery*（指恢复原约束后重算）。改为 *the set … contains …*、*samples*、*the flow from bus a to bus b*、*the dispatch is recalculated* 等通用说法。

**形容人或商业的词用在设备和算法上。** 例如 *discriminatory*、*privilege*、*assets*、*operationally vital*。改为 *priority access*、*critical nodes*、*significant*。

**抽象词和含混词。** 例如 *freshness of inputs* 改为 *timeliness of inputs*，*less realistic* 改为 *less practical*，*dependence* 作表头改为 *main inputs*，*tendency* 改为 *pattern*，*distinguish the candidate components* 改为 *identify the critical components*。

**没有信息的修饰。** 少用 *delve into, seamless, pivotal, comprehensive, notably, it is worth noting that, in this regard, along this line*。

**临时造的连字符词。** 固定搭配不加连字符，例如 *branch flow*、*data flow*。作定语的公认复合词保留，例如 *multi-period dispatch*、*risk-based index*。

**嵌套的 how 从句、连续的 We 开头。** 作者多次要求全文不要出现。

判断办法是在本领域已发表论文里能不能常见到这个搭配。没有把握时换成最普通的说法。

## 作者论文里的常用句式

学习句式的功能，不必每段都套。

- 提出工作：*To address this, this paper proposes …*；*This paper proposes an uncertainty-aware framework for …*
- 承接步骤：*On this basis, …*；*Based on this model, …*；*… is further developed to …*
- 分类：*On the one hand, … On the other hand, …*（确有两个方面时）
- 综述：*Reference [n] developed …*，动词用过去时，接着写方法和发现
- 图表：*As shown in Table IV, …*；*Table II compares …*；*Fig. 3 shows …*
- 解释：*This is because …*；*Consequently, …*；*Thus, …*；*In contrast, …*
- 变量：*where A is …; B is …*，或者 *In (1a), A is … and B is …*

早期论文里的 *pioneer, grapple with, pitfalls, for the first time* 等强烈措辞不沿用，近期稿件已明显收敛。没有充分检索不写首次。

## 术语和缩写

合作者和审稿人最常指出的是前后不一致。每次改完都全文核对。

- **一对一。** 同一对象在题名、正文、公式说明、图内文字、图题、表头中用同一个词。*scenario, case, mode, contingency type* 各有所指，先定义再使用。
- **全称和限定词。** *priority* 有两种含义时写 *queuing priority*。*method* 前面写清是哪一种方法。*larger system* 若指规模，写 *large-scale system*。
- **缩写。** 摘要和正文各定义一次，定义后不再写全称，也不重复定义。只出现一两次的词不设缩写。
- **单复数。** 作名词复数时加 s（*CPPSs are …*），作定语时用单数（*CPPS operation*），特指一个系统时用单数。
- **临时代号。** *Alt1, Alt2* 之类读者要回头查的代号，改用说明内容的名字，如 *topology-based priority*。
- **新术语。** 结果分析里不出现前文没有定义过的概念。

## 拼写、标点和时态

- 跟随现稿。现稿是英式（*modelling, optimisation, centre*）就全文英式，是美式就全文美式，不混用。新稿默认美式，作者另有要求除外。文献题名、机构名和软件名保持原样。
- 列举中最后一个 *and* 前是否加逗号跟随现稿，全文一致。
- 数值和单位之间空一格，如 *5 ms*、*10 MVA*，百分号前不空。
- 既有研究、具体试验用过去时。定义、模型、方法和图表说明用现在时。结论开头可用 *This paper proposed …*，同一节内时态一致。
- 引文形式跟随现稿，全文只用一种。投稿前按目标期刊核对，见 [word.md](word.md)。

## 从批注判断改哪一层

| 作者的批注 | 真正的问题 | 处理 |
| --- | --- | --- |
| 为什么突然提到、很突兀、不连贯 | 缺少引出它的原因 | 先看这个内容是否需要。需要就在前一段末尾补一句原因或移动位置 |
| 太绕、拗口、不知道在说什么 | 主语不明确，或一句里塞了几层条件 | 整句重写。先写谁做什么，再写结果，不在原句上换词 |
| 生僻、有 AI 味、换个词 | 搭配不常见 | 换成本领域的通用说法，并检查全文同类用法 |
| 太抽象、莫名其妙 | 缺少具体的变量、输入或例子 | 写清包含哪些量、怎样进入模型 |
| 变量未解释 | 符号、上下标或集合缺说明 | 补全这一组公式的全部说明，并检查其他公式 |
| 太复杂、变量冗余 | 定义了不必要的中间量 | 删去只用一次的变量，改用常见记号 |
| 太具体 | 摘要或结论里放了算例细节 | 换成一般性的发现，数字只留最关键的一个 |
| 这不是贡献 | 写成了操作过程 | 改成提出的框架、指标或方法，加半句效果 |
| 缺一句总结 | 只列了数字 | 补一句这些数字说明了什么 |
| 类似地调整、全文统一 | 问题不止这一处 | 按同一规则改完全文，并告诉作者改了哪些地方 |

批注指向一处，同类问题往往不止一处。改完后把同样的规则用到本节其余段落。

## 交稿前通读

1. 只读每段首句和末句，能否跟上问题的推进？
2. 有没有 *how* 从句、连续的 *We*、指代不明的 *this, they, the latter*？
3. 每个符号、缩写是否先定义再使用？图中的词在正文里有没有？
4. 有没有一句话要读两遍才懂？拆开它。
5. 删掉所有形容词后，方法的价值是否仍由关系式和结果支撑？
