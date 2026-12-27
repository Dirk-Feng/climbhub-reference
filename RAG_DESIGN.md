# 攀岩教材、本地检索与实验 A

**默认无需下载模型。** 无权重时用中文 BM25 和同义词。有完整向量索引时先做同义词扩展，再用 BM25 和 BGE 稠密向量融合。两种模式都返回教材原文、标题、章节、来源、版本、片段编号和实际排序信息。价格、营业、换线、销售状态和本人权益由 Java 针对本轮时段重新提供。

## 从一次查询看完整链路

在仓库根目录，Python 3.11 或 3.12 可直接试用标准库路径。以下三条命令无需业务系统、模型凭证或网络。

```bash
python3 -m assistant.rag build
python3 -m assistant.rag query '我的小脚点总踩不稳，练什么？' -k 3
python3 -m evidence.v2.rag.verify
```

最后一条核验本次提交的冻结代码、标注及 864 次检索记录，重新计算指标，逐个核对 8,428 个片段编号与所属文档，并比对 Web 看板数据。修改教材或代码后，请在归档版本验证旧实验，在新版本另跑一次评测。

统一启动器提供下列入口。第一次使用会准备项目虚拟环境，下载 Python 依赖。仅显式执行 `rag-models` 下载权重。MacBook Air M3 可用原生 arm64 Python，已核对 PyPI 提供 macOS 14+ 的 ONNX Runtime 1.24.4 arm64 轮子。实测环境是 Linux x86_64，未在 Mac 真机运行。

```bash
./demo rag-build
./demo rag-eval --lexical --split dev
./demo rag-models
./demo rag-build --neural
./demo rag-query '斜板上怎样把重心移到新脚？' -k 3
./demo rag-query '怎么让鞋尖落得轻一些' --method rerank -k 3
./demo rag-eval --split all
.run/venv/bin/python -m unittest assistant.rag.test_retrieval -v
```

也可在自建的虚拟环境中运行 `python -m pip install -r assistant/rag/requirements.txt` 后，依次执行 `python -m assistant.rag models`、`python -m assistant.rag build --neural` 和 `python -m assistant.rag evaluate --split all`。评测默认只用开发集，在 `.run/rag-eval/` 下新建带时间的目录。可用 `--output` 指向尚不存在的目录。评测使用临时新索引，不改在线助手的索引、用户数据或历史成绩。

```mermaid
flowchart TD
    A[Markdown 教材] --> B[清洗、解析来源和章节、切分、去重]
    B --> C[SQLite 事务提交片段与可选向量]
    C --> D[检索器快照]
    E[本轮问题和攀岩术语] --> F[标点归一、短追问补主题、可选别名扩展]
    F --> G[按分类、文档或章节限域]
    D --> G
    G --> H[BM25]
    G --> I[可选 BGE 精确余弦]
    H --> J[RRF]
    I --> J
    J --> K[每篇取一节]
    K --> L[可选前 16 篇成对重排]
    K --> M[截取完整证据与排名]
    L --> M
    H -->|无权重时按篇去重| M
    M --> N[Copilot 引用原文或组装练习]
    O[Java 查询目标时段、墙区、票价、本人授权权益] --> P[Python 校验与跨日规划]
    P --> N
```

例如“缓板上的小脚点不敢踩”，[助手的引用编排](assistant/copilot/answers.py) 分别读取 [小脚点的可能原因和渐进承重](assistant/rag/docs/tiny.md)、[安静脚练习](assistant/rag/docs/silent.md) 与 [缓板不同接触面](assistant/rag/docs/slab.md)。它可以描述可尝试的训练动作。要回答“明天下午哪家馆可以练”，还要核对 Java 返回的具体日期、时段和墙区。即使有缓板，仍无法保证某条 V3 线路可用。

多日练习按教材中的课程顺序取段。例如脚法课用 [精准、平衡、迁移](assistant/rag/docs/drill.md)，再给出 [恢复提示](assistant/rag/docs/recovery.md)。开发复核发现相近的小标题融合后有时同分，直接取第一名会把第三阶段安排到第一场。现使用 `doc_ids` 加 `section` 明确指定已知章节，章节删除后不允许用其他相似段落填补。此类按课程索引定位的结果不计作自然语言检索器答对的问题。实验 A 的每次搜索只传原始问句和策略。

## 资料如何维护

[教材目录](assistant/rag/docs/) 含 48 份原创中文演示教材，共 204 节，正文 13,507 字符。每节 53 至 86 个字符，围绕一个判断依据、练习步骤或限制条件。技术 54 节、训练 47 节、入门 29 节、脚法 26 节、演示规则 19 节、墙型 13 节、装备和安全各 8 节。教学内容由 AI 辅助编写，版本 2026.12.27，未作专业教练或医疗审校。没有从外部攀岩教材摘录正文，也没有署名虚构教练。关于票卡适用范围和有效性的演示说明对照了 [业务协议](COMMERCE.md) 及 [CommerceStore.Balance](src/main/java/hub/CommerceStore.java)。涉及保护操作、伤病和高风险动作时，教材只提供一般注意事项和现场求助建议。

**新增或替换**时，在教材目录里用小写 ASCII 字母、数字、下划线或连字符命名 Markdown 文件，文件名去掉扩展名后作为稳定的 `doc_id`。顶层标题、分类、版本、来源和非空二级标题必填。未来引入外部资料时，请先核查许可，在来源字段写清出处、授权、获取日期，并更新版本。示例格式如下。

```markdown
# 脚步练习
分类: 脚法
版本: 2026.12.27
来源: ClimbHub 原创演示教材

## 检查落脚
观察踩点之后是否需要再挪动脚尖。
```

1. [index.py](assistant/rag/index.py) 读取 UTF-8，处理 BOM、Unicode NFC 和多余空白。默认按标题分块，长节每 180 字符截取一段，重叠 20 字符，保持小节边界。当前所有小节都能完整保留。对照策略 `--chunking fixed` 在同一篇内每 100 字符取一段、重叠 20 字符，跨节时保留全部相关小标题。
2. 片段编号由文件名、版本、章节和规范化正文的摘要组成。对相同正文做 SHA-256 全文去重，按文件名顺序保留首个来源。未做语义近重复消除，避免合并方向相反或边界条件不同的动作。多来源版本管理仍需扩展。
3. 运行 `./demo rag-build --neural` 重新扫描文档并仅写入变更项。缺失的记录会删除，新增或修改的记录重新编码。直接移走资料后再次构建即可让旧章节退出检索。解析出错或编码失败时，失败事务不会提交部分新内容。要从零重建用 `--rebuild`，仅影响本地对应切分的检索索引。
4. 服务在文件名、修改时间或数据库文件时间变化时重新读取资料。若用户编辑了文档却未构建新向量，自动模式先切到更新后的词法检索。再次运行神经构建恢复融合。历史对话中的引用是当时的快照，不回写旧消息。
5. 资料同步是一次全量扫描加增量写入。SQLite 以 `.run/rag/heading.db` 和 `.run/rag/fixed.db` 分开存储。BM25 词频表加载时在进程内重建。现有演示只考虑单机、小规模文档，未做跨进程分布式失效通知。

[回归测试](assistant/rag/test_retrieval.py) 包含重复导入、删改、坏文档、版本追踪、切分重叠、元数据限域、短追问、无匹配、上下文预算、排序指标、依赖缺失降级和神经增量索引与全量索引逐字节相等。当前七项在安装可选模型后都通过，`python -S` 跳过需要第三方依赖的一项，其余六项通过。

**干净环境复测**。另从 `c253199` 导出 [记录中列出的 RAG 文件](evidence/v2/rag/clean.json)，在新的 Python 3.12.14 虚拟环境中只安装检索依赖，显式重新下载并核验模型。强制重建编码 204 段，第二次启动复用全部向量，另一进程完成中文精排查询。七项测试通过，单独训练生成的排序器 JSON 与仓库版本 SHA-256 一致。这项复测仅覆盖检索模块。

## 排序的工程选择

| 参数 | 执行方式 |
|---|---|
| `bm25` | 中文连续二元、三元字串与完整领域词，英文和 V 等级保留整词。过滤疑问词与量词。小标题在词频中计两次。BM25 取 k1=1.2，b=0.75。 |
| `lexical` | 先补充“插旗→旗式”“sloper→圆包”等同义词，再运行 BM25。无模型时默认。 |
| `dense` | BGE 中文 v1.5 小模型，L2 归一化的 512 维向量精确内积。 |
| `hybrid` | 稀疏和向量按片段名次融合，名次从 1 开始，分数为各路 `1/(60+rank)` 之和。稀疏无命中不贡献分数。 |
| `rerank` | 融合后每篇只留首节，取前 16 篇，使用本地训练的成对排序模型重排。 |
| `rewrite` | 同义词扩展后运行两路融合。安装完整向量时默认。 |

[retrieve.py](assistant/rag/retrieve.py) 接收 `search(query, k=5, topic=None, doc_ids=None, section=None, previous="", max_chars=2000)`。短于 15 字符的追问可附加上次技术主题的最后 100 字符。最多返回 50 篇，按完整片段控制正文字符数。每篇保留一节，`ranks` 为去重前各路的片段名次，重排名次对应去重后的候选集。分数随策略而变，不能当成跨策略可比的概率。自动模式在没有任何词法命中且最高余弦低于 0.60 时返回空列表。阈值只是启发式拒答条件，无法单靠它保证识别库外问题。显式指定实验策略会报告缺失依赖错误，防止把降级结果计作向量实验。

用环境变量 `CLIMBHUB_RAG_METHOD=lexical` 能在已安装模型的机器上强制词法路径，`CLIMBHUB_RAG_METHOD=auto` 恢复自动选择。为考察召回本身，实验显式指定方法，不触发自动阈值和助手中的医学、即时事实等策略。

### 本地模型来源和代价

- 原模型是 BAAI/bge-small-zh-v1.5。云环境未允许 Hugging Face 直连。实际取得的是 [npm 上仅含权重和分词器的分发包](https://registry.npmjs.org/@lemoncat7%2fdsh-companions-bge-small-zh/1.0.0)，上游 Xenova/bge-small-zh-v1.5 修订 `75c43b069aac4d136ba6bc1122f995fedcfd2781`。获取日期 2026-12-27，包声明模型为 MIT，中文 BERT 词表为 Apache-2.0。下载后保留 NOTICE、许可证、模型清单、24,010,842 字节的 int8 ONNX 与 439,125 字节的分词器文件。仓库不提交模型权重。
- [neural.py](assistant/rag/neural.py) 固定压缩包和两个资产的 SHA-256，只取白名单文件，不执行安装脚本或远端代码。ONNX Runtime 只用 CPU，算子内和算子间线程均为 1。WordPiece 最长 384 tokens，查询加中文检索前缀，文档由标题、小标题和正文拼成。取最后一层 CLS，按条编码以避免动态量化区间随批次而变。
- 向量按小端 float32 存 SQLite BLOB，全量加载后用 NumPy 精确计算余弦。204 条向量只需 417,792 字节。此规模没有召回近似损失，也不需要独立向量服务。若增长到百万条，单向量矩阵就约 2 GB，应实测 FAISS、Qdrant 或 Milvus 的索引构建、过滤语义、召回和尾延迟，再决定是否采用 ANN。
- 精排采用冻结 BGE 的中文联合编码和本项目训练的线性排序头。对问句和候选一起编码，取每个问题 token 与文段 token 最大余弦的均值和最小值，再加独立向量余弦、log(1+BM25)、标题与正文词项覆盖率，共六个特征。此方法借鉴 MaxSim，未加载 ColBERT 或 BAAI 的通用重排权重。
- [训练文件](assistant/rag/training.tsv) 按每篇两问单独编写，共 96 问。每问挑指定文档的最高片段为正样本，其余最靠前五篇为难负例，形成 480 对。训练未读取 Arena 的问题与标注。分词和同义词调整参考过开发集，且同一主题的其他文章可能被当成负例。两者都会影响泛化。运行 `.run/venv/bin/python -m assistant.rag.train` 可以查看重新拟合的 [系数](assistant/rag/ranker.json)，不会覆盖历史模型。[train.py](assistant/rag/train.py) 对特征差归一化后用牛顿法最小化成对 logistic 损失和 L2 正则。不同平台的浮点末位可能有差异。

## 实验 A 结果

[标注](assistant/arena/rag/) 由独立评测 Agent 根据预先提供的文档主题清单在 `3255efd` 冻结，开发 48 题，留出 24 题。标签为 2 的文档视为直接相关，1 表示可参考，未标文档记 0。每题先在去重后的文档序列上计算 Recall@K（前 K 直接命中数除以该题所有直接相关数）、MRR@10（首个直接相关名次的倒数，未出现为零），再跨题取宏平均。NDCG@10 的分子为前十各名次的 `(2^相关度-1)/log2(名次+1)` 之和，分母为把该题全部标注文档按相关度降序排列的理想前十得分。

[首轮开发](evidence/v2/rag/dev-first/summary.json) 中章节 BM25 的 Recall@5 为 73.96%。过滤“只手点”等跨词边界误命中、引入领域词，保留了 [词法中间实验](evidence/v2/rag/dev-lexical/summary.json) 和 [调整后的开发结果](evidence/v2/rag/dev/summary.json)。在读取留出集前将 [选择依据](evidence/v2/rag/selection.md) 与程序一起冻结到 `72bcf87`。以下是同一次冻结运行，两种切分、六种策略、两套数据合计 864 次检索。所有结果包括失败均保留。

### 章节切分的首次留出结果，24 题

| 方法 | Recall@5 | Recall@10 | MRR@10 | NDCG@10 | 均值 ms | P50 ms | P95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 52.08% | 75.00% | .452 | .481 | .61 | .57 | .83 |
| 改写 + BM25 | 52.08% | 75.00% | .452 | .481 | .61 | .58 | .85 |
| Dense | 70.83% | 85.42% | .726 | .657 | 13.96 | 13.79 | 15.53 |
| Hybrid | 75.00% | 83.33% | .691 | .649 | 14.97 | 14.93 | 16.38 |
| Hybrid + 精排 | 77.08% | 87.50% | .610 | .619 | 627.59 | 566.43 | 912.25 |
| 改写 + Hybrid | 75.00% | 83.33% | .691 | .649 | 14.22 | 13.91 | 18.40 |

**取舍**。开发集章节改写融合和精排的 Recall@5 都是 96.88%，MRR@10 都是 .874，前者无需为每个候选再做推理。留出集精排的 Recall@5 高 2.08 个百分点，MRR@10 却低 .081，平均查询耗时约为改写融合的 44 倍。Dense 在这批题中首个直接文档的平均排名表现更好。改写与普通融合的四个留出指标相同，扩充词典未体现留出增益。样本少，留出题多为生活化改述和多个相关文档，无法据此推断普遍优劣，也不按这批题重新选择默认值。

**切分影响**。固定窗口 181 段，留出集改写融合 Recall@5 为 68.75%，MRR@10 为 .729。章节方案召回更多相关文档，固定方案的第一个命中往往更靠前。固定窗口 Dense 的 Recall@5 为 75.00%，高于章节 Dense 的 70.83%。章节方案更适合直接显示完整练习、适用前提和退出条件。两种切分的平均段长与段数也不同，不能把差异全部归因于边界选择。

**性能边界**。Linux x86_64，Python 3.12.14，NumPy 2.4.3，ONNX Runtime 1.24.4，Tokenizers 0.22.2。独立新建纯文本 SQLite 耗时 14.66 / 15.24 ms，体积 124 / 132 KiB，顺序为章节 / 固定。含向量重建耗时 6.37 / 6.84 秒，体积 844 / 752 KiB，载入并建立内存词频表耗时 29.87 / 37.56 ms。评测进程峰值 RSS 113.7 MiB，启动计量时 18.05 MiB。两套索引按顺序运行，第一套包含首次加载模型。延时计一次 `Retriever.search`，不含索引构建、HTTP、Java 查询和生成，百分位按向上取整的名次计算。共享 CPU 上每种组合只测一轮，尾延迟会受并行任务影响。

### 失败怎样排查

- `r-h09` 用“转胯”描述“转髋”。Dense 首位命中，融合后目标却跌出前十。两路都命中的弱匹配可能压过仅向量命中的强匹配。下一轮可以在新开发集上考察校准分数和候选多样性。
- `r-h11` 用户问手抓圆包如何利用摩擦，首条检索到了脚底摩擦，第二篇才是圆包。可考虑用身体部位元数据检验引用组合。
- `r-h14` 命中热身教材，却给出“状态检查”一节。文档相关不等于所选段落能够解答问题。`r-h04` 则有未被列为相关的段落实际解释了踩斜面的办法。冻结标签没有因个案回改。
- [首段支持度逐条初评](evidence/v2/rag/support-audit.md) 中，24 个首位段落有 9 个直接支持、7 个部分支持、8 个支持不足。该初评由开发 Agent 完成，仍待人工复核。它没有评价模型生成质量，也没有评价跨资料组合后的最终答复。

[运行清单、构建计时及哈希](evidence/v2/rag/frozen/run.json) · [24 组汇总](evidence/v2/rag/frozen/summary.json) · [原始排名与逐题时间](evidence/v2/rag/frozen/raw.jsonl) · [指标源码](assistant/rag/evaluate.py) · [核验程序](evidence/v2/rag/verify.py)

## 实际参考资料

以下为 2026-12-27 读取的公开资料，仅用于理解工程方法。

- [Datawhale All-in-RAG 文本分块](https://github.com/datawhalechina/all-in-rag/blob/main/docs/chapter2/05_text_chunking.md)、[混合检索](https://github.com/datawhalechina/all-in-rag/blob/main/docs/chapter4/11_hybrid_search.md)、[评估介绍](https://github.com/datawhalechina/all-in-rag/blob/main/docs/chapter6/18_system_evaluation.md)。采用固定与结构切分对照，区分检索指标与回答支持度。
- [FlagEmbedding 嵌入说明](https://github.com/FlagOpen/FlagEmbedding/blob/master/research/baai_general_embedding/README.md)。采用 CLS 与查询前缀，避免按绝对余弦进行过强判断。[分发包的来源与许可](https://registry.npmjs.org/@lemoncat7%2fdsh-companions-bge-small-zh/1.0.0) 可与本地 `.run/rag/bge/model-manifest.json` 对照。
- [FAISS IndexFlat](https://github.com/facebookresearch/faiss/blob/main/faiss/IndexFlat.h) 和 [Qdrant RRF 源码](https://github.com/qdrant/qdrant/blob/master/lib/segment/src/common/reciprocal_rank_fusion.rs)。借鉴全量向量精确比较和名次融合思路，本项目直接使用 SQLite 与 NumPy 实现。
- [ColBERT](https://github.com/stanford-futuredata/ColBERT/blob/main/colbert/modeling/colbert.py) 与 [BGE-M3](https://github.com/FlagOpen/FlagEmbedding/blob/master/research/BGE_M3/modeling.py)。借鉴逐 token 最大相似度，结合中文联合编码做轻量训练实验。
- [BEIR 排序评估](https://github.com/beir-cellar/beir/blob/main/beir/retrieval/evaluation.py)。参考逐题计分和宏平均，当前项目自行实现上述定义，没有调用外部评判服务。
