# ClimbHub Reference V2 交付报告

**2026 年 12 月 27 日 · [PR #2](https://github.com/Dirk-Feng/climbhub-reference/pull/2) · 等待审查，未合并**

建议作为本地学习和演示的稳定参考候选。用户可以在同一段对话中从技术问题出发，带着预算找馆，再按整周的可用时间安排训练。推荐可回到教材原文和岩馆详情核对。系统仅使用虚构业务，助手不会替用户购票、扣次或核销。首次独立留出、修复后的回归和真实本地生成分别记录。外部生成服务、Mac 真机和专业教练审阅仍待验证。

[启动说明](README.md) · [产品路线](WEB_V2.md) · [架构和模型](AGENT_V2_ARCHITECTURE.md) · [RAG 设计](RAG_DESIGN.md) · [实验报告](AGENT_EVALUATION.md) · [面试练习](AGENT_INTERVIEW_GUIDE.md) · [恢复记录](PROGRESS.md)

![初始演示账号的一周训练与费用](evidence/v2/web/weekly.png)

## 1　版本、范围和审查入口

仅对 [Dirk-Feng/climbhub-reference](https://github.com/Dirk-Feng/climbhub-reference) 开发。挂载副本开始时是较早的 `work` 提交 `0218006`。核对 GitHub 后从远端 main 创建 `codex/agent-v2`，保留 `174c950`、`6df6831`、`de4c537` 和以前全部实验。没有直接写 main、强推或合并。

| 标识 | 作用 |
|---|---|
| [PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1) 和 [v1.0.0](https://github.com/Dirk-Feng/climbhub-reference/tree/v1.0.0) | 核对合并点 `757559f73d24ab0522f79882a8c246d1457392b7`，补建并推送同一提交的稳定标签。 |
| `3255efd`、`c99e0f4` | 在实现针对性优化前分别冻结检索与对话标注。 |
| `72bcf87`、`002e720`、`97e3641` | 冻结检索选择，归档检索和 Agent 首次留出。 |
| `bcfe244` | 从 GitHub 另行克隆的 V1 全量回归提交。 |
| `6be750549269c7dec0b2a134adba77547a399bca` | V2 专项验收提交，含候选属性、课程、独立判分与看板。 |
| `0bedc7391121ce6f2d6199d94e9e6941e43c3d9e` | 最后一次运行时代码提交，补充共用岩墙礼仪、否定词与权限回归测试。此后仅补材料和离线核验。 |
| [PR #2 最新提交](https://github.com/Dirk-Feng/climbhub-reference/pull/2/commits) | 交付分支 `codex/agent-v2` → `main`。最终文档自身的提交号见该页末行和 PR 正文。`git rev-parse HEAD` 可核对本地版本。未打 V2 发布标签。 |

## 2　从问题到改期

1. 启动后进入 [岩友助手](http://127.0.0.1:18742/#chat)。先问“我稳定爬 V3，缓板小脚点总踩不稳，应该怎么练”。点编号查看[技术答案](evidence/v2/web/technique.png)和[原文](evidence/v2/web/source.png)，留意“可能的原因”和“现场确认”的区别。
2. 追加“我在杭州，明天下午能练这个吗？100 元以内，最好最近换线”。核对[推荐卡](evidence/v2/web/joint.png)、墙区、单次票、营业和参考距离。选择按需发现，追问岩友怎么看，展开[执行轨迹](evidence/v2/web/trace.png)查看新增工具。可进入详情、月历，再回到当前会话。
3. 用 user1 模拟登录，新建对话并允许只读查询本人票卡。问“我目前稳定 V3，最近冲 V4，主要练脚法和静态平衡。周三、周五晚上和周末下午有空，安排两到三次，优先用现有次卡，额外总预算 100 元。”助手先追问城市，补充“杭州”。
4. 项目固定的初始演示时间是 2026-06-10 周三上午 10 点。三个时段分别为 10 日和 12 日 19 点、13 日 15 点，江湾馆单场票价 98 元，模拟余次依次为 4、3、2，合计新增 0 元。点击第三场改到 14 日下午，[前两场保持不变](evidence/v2/web/rescheduled.png)。在[手机日程](evidence/v2/web/schedule-mobile.png)也能点开引用和改期。
5. 商家端把推荐墙区设为换线，再点重新规划。实际集成测试中，12 日江湾馆的目标墙临时换线，该场移到云栖馆，另两场继续用卡，合计新增费用由 0 变成 88 元。恢复排期后，商家另外实际核销了 4 次。此时次卡只剩一次，预算 100 元只够排两场，需自付 88 元。预算收紧到 87 元，系统返回无解。时间卡另测首次模拟入场后恰好到期的第二场，按自付计算。对照[实际记录](evidence/v2/checks/v2-integration.json)，真实卡只受商家和测试用户操作影响。
6. 发送“以后帮我记住，稳定 V3，不太喜欢大仰角，通常周末下午有空，最好能停车”。确认[偏好草稿](evidence/v2/web/preferences.png)后保存。新会话提“杭州明天下午想练抱石”，观察停车排序。指定今天专门练大仰角，当前条件优先。暂停后再查，随后删除并回读。
7. 在[独立看板](http://127.0.0.1:18742/arena.html)比较[检索](evidence/v2/web/retrieval.png)、[工具](evidence/v2/web/arena.png)、记忆与费用。选择[本地首测](evidence/v2/web/local.png)和[同题复测](evidence/v2/web/local-retest.png)，区分发生接管的任务与全程模型样本。另见[手机入口](evidence/v2/web/mobile.png)、[桌面入口](evidence/v2/web/welcome.png)。

**单独复跑任务原话**。在恢复初始数据的工作副本上，用 user1 登录、真实网关和本机 BGE 另跑了 [11 轮](evidence/v2/checks/walk.json)。按原话询问缓板脚法、静态平衡找馆、本人次卡联合推荐和每周计划。随后将周三改到周四、取消预算、要求停车并撤销授权。未授权重排仍保留时间和停车要求，三场按 98 元单票估算合计 294 元，未再调用权益工具。实际票夹前后一致，偏好仍关闭，演示账号已退出。这组记录使用离线动作决策，和真实 Qwen 推理分开。

## 3　实现了什么

- **执行框架**。V1 LangGraph 兼容入口继续服务旧客户端。V2 使用 Python 3、FastAPI、Pydantic、httpx、asyncio。单个 Agent 负责条件和任务，独立工具并发取证。动态、全量和按需发现共用动作校验、用量和预算。模型可选动作和软偏好，取证后用有界搜索和 Java 复核。失败时重算一次或明确停止。NDJSON 只传阶段与结论。
- **知识层**。48 篇 AI 辅助原创中文演示教材，204 个章节。演示规则对照本项目的交易接口与有效期逻辑。清洗、来源、去重、稳定编号、增量替换与删除均落在 SQLite。无模型时使用中文 BM25 和术语改写。下载模型后用 BGE-small-zh-v1.5 的量化 ONNX，512 维精确余弦和 BM25 经 RRF 融合。204 个向量的章节索引 844 KiB，首次构建 6.37 秒，评测峰值 RSS 为 113.7 MiB。精排采用冻结 BGE 联合编码与自行训练的成对排序头，96 个独立训练问题形成 480 对。模型来源、算法和索引更新见[检索说明](RAG_DESIGN.md)。
- **训练与事实**。技能课程按已审阅的文档和章节顺序定位，开放咨询按问题检索。已知课程定位不能当作通用检索命中。真实排期、价格、活动、评价和权益全部走受控 Java 接口，教材无法证明某条线路存在。动态规划在日期之间共享余次和模拟激活日期。先满足硬条件和总预算，再考虑次数、增量费用与软偏好。详见[接口](CONTRACT.md)与[跨日求解](assistant/copilot/planner.py)。
- **记忆和权限**。Java 管理 20 分钟会话、修订号和最长 35 秒单轮凭据。长期偏好由用户确认后经 Java 保存。两次肯定含停车需求的推荐可以触发待审草稿，系统不自行学习或更改代码。算法不把上一轮余额、营业或旧授权当成事实。
- **扩展**。SDK 的 MCP stdio Server 和独立 Client 实测公开查馆、日历、教材三项。技术分析、训练计划、岩馆比较三份 SKILL.md 按元数据发现，按任务加载。主程序保留直接函数调用。参考 OpenAI Agents SDK、Pi 的循环与事件、Anthropic 的分工和复核、Hermes 的受控经验、Datawhale 的检索与评测以及 MCP 与 Agent Skills 规范。查阅范围、替代方案和无法读取的 DeepSeek 地址见[来源表](AGENT_V2_ARCHITECTURE.md#开发前查阅过的资料与取舍)。
- **多 Agent 分工**。在本次开发中由独立评测、检索、Web 三个专项和主开发共同完成。产品运行时采用单 Agent，共享一个版本的时段、权限和票卡账本，未引入运行时多模型协商。

## 4　评测结论和失败案例

### 检索实验 A

独立冻结 72 题，开发 48 题、留出 24 题。两种切分、六种检索方式共 864 次查询。表内采用章节切分首次留出。文档级直接相关标签用于 Recall 和 MRR，NDCG 使用两级相关性。[原始结果及每条排名](evidence/v2/rag/frozen)与[开发期预选记录](evidence/v2/rag/selection.md)可追溯。

| 方法 | Recall@5 | Recall@10 | MRR@10 | NDCG@10 | 平均 / P95 毫秒 |
|---|---:|---:|---:|---:|---:|
| BM25 | 52.08% | 75.00% | .452 | .481 | 0.61 / 0.83 |
| BGE | 70.83% | 85.42% | .726 | .657 | 13.96 / 15.53 |
| RRF 融合 | 75.00% | 83.33% | .691 | .649 | 14.97 / 16.38 |
| 融合再精排 | 77.08% | 87.50% | .610 | .619 | 627.59 / 912.25 |
| 术语改写后融合 | 75.00% | 83.33% | .691 | .649 | 14.22 / 18.40 |

开发集的章节改写融合和精排 Recall@5 均为 96.88%。前者延迟更低，因此在揭晓留出结果前选它作为安装完整向量后的默认。首次留出的精排召回高 2.08 个百分点，首个相关结果的倒数排名反而降低。改写没有在这批留出题上改善普通融合。同样的改写融合改用固定分块，Recall@5 为 68.75%，MRR 为 .729。不同方案对段落完整性和首条命中有不同代价。

[首位片段审阅](evidence/v2/rag/support-audit.md)只判 9 条直接支持、7 条部分支持、8 条不足。该审阅关注首条片段，和命中整篇文档、回答是否使用正确依据有不同分母。教材与标签为 AI 辅助构建，尚无教练盲审。

### Agent 实验 B 至 E

新题共 120 个场景、190 轮用户发言。69 个开发场景，51 个留出场景。每个场景须所有轮次通过。首次运行共存档 392 条场景配置记录、747 轮。**这里模拟模型决策和私有票夹、偏好及指定变化，真实调用本地知识索引和 Java 公开 GET。** 真实身份和业务变更见下一节。不同任务配置会复用同一场景，不能把配置数量当独立样本数。

| 实验 | 首次结果 | 采用的做法 |
|---|---|---|
| B 工具发现 | 动态、全量、按需各 68/69 开发、45/51 留出。定义总字节分别为 154,529、584,374、492,841，工具调用分别为 455、455、518 | 默认动态。单独的合成决策探针中，全量和按需能补回遗漏评价，动态办不到。 |
| C 长对话 | 仅最近六问 0/6。摘要、摘要加两问、按需选择各 6/6 | 保存结构化状态并选择相关近期问题。近期组同时移除了应用状态，无法单独归因于截断。 |
| D 联合问答 | 仅业务与加入知识的业务轮次都为 14/14。综合成绩从 0/14 到 12/14 | 引用属于联合评分条件。加入知识后能支持练习，不能据此推断价格更准确。 |
| E 权益排期 | 单次 18/19，多次 26/27，变更 6/6。另有 500 组小规模独立枚举全部与求解器一致 | 保留确定性账本和再次查证。枚举只验证有限规模下的可行性和最优解。 |

首测每种策略合计 113/120。硬条件 144/145，非首轮完整通过 69/70，必要追问 8/8，费用 123/124，权益 25/25，排期 40/40。给出的 167 个推荐场次未发现结构化公开字段错误，漏答另计。302 个引用都能定位，但在 17 条有知识目标的留出消息中，AI 复核只有 9 条支持充分、5 条部分、3 条不足。

`f2d922e` 修复后，原题三策略分别 69/69 和 50/51。联合任务 14/14，单次、多次和变化分别为 19/19、27/27、6/6。17 条有知识目标的回答再次检查为 11 条充分、5 条部分、1 条不足。另有两条库外问题已明确拒答。**这是看过错题后的回归。首次 45/51 保留为独立留出成绩。** 其中 `sport-override` 预期有咖啡的云栖馆可以练顶绳。实际墙型仅明确标注直壁和先锋，缺少顶绳证据，系统保留无解和计分失败。没有更改预期。

后续还修正了等级换算误当自述、话题切换、旗式练习场地前提、两场训练中冲级引文只在资料列表出现的问题。发现排队与避让问题被当成落地技术后，又补充了共用岩墙的礼仪指引。这类问题的自动分数不能反映遗漏，仍需逐句核对。分配置的耗时、错误和引用判据见[完整实验](AGENT_EVALUATION.md)。原始记录分为[首次](evidence/v2/arena/raw.jsonl)、[修复后](evidence/v2/arena/regression/raw.jsonl)、[独立费用枚举](evidence/v2/arena/planner.jsonl)。

### 最终版本的复跑

在初始数据上，[2040660 的独立全量复跑](evidence/v2/checks/final-arena/summary.json)仍为每种策略 119/120。[最后一次代码更改后的全量复跑](evidence/v2/checks/review-arena/summary.json)中，**动态、全量各 119/120，按需发现 118/120**。三种策略在原留出题仍各 50/51。按需发现另有一题 `depleted` 在和浏览器测试共用机器时查馆超时，应用未返回未经核实的计划。其余测试结束后，同配置[单独重试](evidence/v2/checks/depleted-retry/summary.json)三种均通过，完整复跑中的失败照计。看板保留先前归档版本，详见[分版本复盘](AGENT_EVALUATION.md#交付前复跑与实际超时)与[离线审计输出](evidence/v2/checks/audit.txt)。

## 5　真实推理和模拟的区别

- **已运行的本地模型**包括 BGE、成对精排和 llama.cpp b8175 的 Qwen3-0.6B Q4_K_M。已执行权重下载校验。[中文问题探针](evidence/v2/checks/qwen.json)实际调用知识工具，模型决策报告输入 309、输出 12 Token。再给首段证据生成中文，输入 115、输出 58 Token。结果基本复述了该段并带 [1]，不证明开放问答或推理准确率。产品回答按已查证据合成。
- **真实模型选择工具**的 `j-foot` 首测三种策略全部回退。解码约束剔除重复和未准备好的动作后，同题三次复测都由模型完成选工具。另选四题分别实测一次，脚法与剩一次卡的多日计划无回退，活动评价和用卡找馆在约 21 秒时由规则补完。每次真实用量和模型响应时间见[原始样本索引](AGENT_V2_ARCHITECTURE.md#小样本能证明什么)。用量缺失处不估算，样本数不支持比较模型优劣。
- **外部生成服务**仅实现配置和协议适配。没有请求付费模型。合成响应测过语义读取、补查、无效参数、用量预算和替代候选。外部供应商的模型能力、计价、缓存字段、流量限制和特定 Schema 支持均未验证。
- **只读 MCP**使用真实 SDK 和本地独立进程，分别在[词法](evidence/v2/checks/mcp.json)和[本地向量](evidence/v2/checks/mcp-neural.json)下对比直接调用、参数错误、Schema 与私有工具拒绝。Skill 发现、按需读取和拒绝无效名称由[测试](assistant/test_copilot.py)覆盖。

## 6　整栈验收记录

三次从 GitHub 克隆或更新到指定提交，使用各自的目录、Python 虚拟环境与前端依赖。共享同一个项目专用 Compose 名称和端口，每次先停止前一个副本。独立于其他项目。云端 Linux x86_64 使用 JDK 21.0.13、Maven 3.9.11、Node 24.22.3、Python 3.12.14、Chromium 156、Compose v2.40.3。下载使用环境已有代理和依赖缓存，没有在空白操作系统上重装整个工具链。

| 验证范围 | 实际结果和查证 |
|---|---|
| V1 开发前基线与 V2 分支上的兼容性 | [接管基线](evidence/v2/baseline/v1.json)和[干净回归](evidence/v2/checks/v1/round3.json)中动态、全量各 116/116。四个脚本摘要相同。保留[跨实例授权](evidence/v2/checks/v1/consent.json)和[上下文观测](evidence/v2/checks/v1/context.json)。 |
| `./demo test --yes` | `bcfe244` 上退出 0。[摘录](evidence/v2/checks/v1/acceptance.txt)包含 11 项 Java 单测和 8 项真实 MySQL 集成，74 项 Python 中通过 73、跳过需要神经检索的一项。原三端交互、前台 11 个检查点、排期、治理、交易与双节点竞争均通过。 |
| 并发、事务、重启 | 100 个请求抢 10 个名额，发 10 张卡。跨店最后一次核销只有一个成功。36 笔订单、22 次核销、12 次撤销，70 条事件与 70 条消费回执对账一致。滚动重启及整栈停启后[12 张表](evidence/v2/checks/v1/persistence.json)有序摘要一致。 |
| 首次 V2 克隆 | `190be99` 运行至浏览器通过后，新增集成脚本重复打开已用过的 httpx 客户端，提前退出。修复为由调用方关闭连接后完成余下验证。未把这次中断计作完整通过。 |
| `CAPTURE=1 ./demo v2-test --yes` | `6be7505` 在另一干净副本[完整退出 0](evidence/v2/checks/v2-acceptance.txt)。11 项 Java 单测，75 项 Python 中通过 74 项、跳过需权重的一项。确认换线、共享余额、卡的到期边界、跨用户拒绝、跨协议隔离、偏好与余额跨重启保持及偏好删除。 |
| 安装可选模型后 | [75 项 Python 通过](evidence/v2/checks/python-neural.txt)。[独立 RAG 环境](evidence/v2/rag/clean.json)从头下载并构建，二次运行复用 204 个向量，重新训练得到的精排参数与仓库逐字节相同。 |
| 浏览器 | [13 轮真实接口](evidence/v2/web/browser.json)及[看板检查](evidence/v2/web/dashboard.json)保留 14 张 PNG。模拟 390 × 844 手机与 1440 × 1000 桌面，首页另查窄屏。独立看板不取业务数据，核对 24 行检索与 82 行 Agent 汇总。 |

V1 全量测试与 V2 专项的提交不同。两者之间变更限于 V2 决策、建议、独立判分、评测看板、测试和文档，Java、V1 运行图及冻结评测脚本相同。之后在 `0bedc73` 仅调整 Python 问答与相应测试，未重跑整套交易和栈重启。对该修订分别重跑[带权重](evidence/v2/checks/review-neural.txt)和[无权重](evidence/v2/checks/review-lexical.txt)的 Python 测试，共 76 项，前者全部通过，后者跳过 1 项。再次通过[浏览器全流程](evidence/v2/checks/review-browser.txt)。另有[五次真实网关问答](evidence/v2/checks/etiquette.json)，核对共用场地礼仪和他人票卡拒绝。V1 的故障注入、扩展压测和自托管 Jenkins 是历史工程入口，本轮没有重跑这些额外项目。

## 7　Linux 和 MacBook Air M3 复跑

在 macOS 上使用原生 arm64 工具链，安装 Docker Desktop、JDK 21、Maven 3.9、Node.js 22.12+、Python 3.11 或 3.12、curl 和 Git。让 `java`、`javac` 和 `python3` 指向对应版本并先启动 Docker。可从 Docker 的 4 核和 6 GB 内存配置开始，按实际占用调整。ONNX 使用 CPU，生成演示只需约 397 MB 的 Q4_K_M 权重，加上推理缓存和运行时开销。Mac 24 GB 设备的实际吞吐和散热没有实测。首次拉取依赖需要网络及该私有仓库的只读权限。

```bash
git clone --branch codex/agent-v2 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
./demo doctor
./demo up
./demo status
```

无密钥即可打开 [Copilot](http://127.0.0.1:18742/#chat)。[恢复后的八项服务](evidence/v2/checks/ready.txt)均就绪，应用默认只监听本机。`up` 保留本项目已有数据，`down` 停机保留卷。可选神经索引、MCP、模型评测和归档验证如下。模型生成服务的安装命令在[本地生成与复跑](AGENT_V2_ARCHITECTURE.md#本地生成与复跑)。

```bash
./demo rag-build
./demo rag-models
./demo rag-build --neural
./demo rag-eval --split all
./demo mcp-test
CLIMBHUB_RAG_METHOD=rewrite ./demo agent-eval --split all
.run/venv/bin/python -m evidence.v2.verify
```

最后一条只核验历史归档，可单独在装好基础 Python 依赖后执行。它核对冻结摘要、重算汇总、检查引用与分配、比对看板和截图尺寸，不调用 Java 或模型。核验不能代替真实重跑或专业审阅。

需要重测交易时，先确认使用可丢弃的本参考项目演示环境。下列每个 `--yes` 命令会清空专用 MySQL、Kafka 卷和缓存，必须串行。V1 验收会写回工作副本的部分证据，宜用独立克隆，避免覆盖自己的实验。

```bash
(cd web && npm ci && npx playwright install chromium)
./demo test --yes
./demo v2-test --yes
./demo reset --yes
./demo status
```

## 8　如何学习和判断边界

1. 先跟一轮周计划和改期。对照 [GuideAccess](src/main/java/hub/GuideAccess.java) 与 [runtime.py](assistant/copilot/runtime.py)，区分用户输入、短期状态和当前授权。
2. 进入 [state.py](assistant/copilot/state.py)、[planner.py](assistant/copilot/planner.py)，手算只剩一次卡的两日计划，再读[独立穷举](assistant/arena/verify_planner.py)。用真实改期与换线复现账本重算。
3. 读 [retrieve.py](assistant/rag/retrieve.py)、[provider.py](assistant/copilot/provider.py)、[answers.py](assistant/copilot/answers.py)，分别观察召回、工具选择、引用合成。再到 [judge.py](assistant/arena/judge.py) 找出自动评分的盲点。
4. 参照[面试材料](AGENT_INTERVIEW_GUIDE.md)重做一个练习，说明哪些结论来自复现，哪些只是参考工程里的数据。本工程由 AI 辅助实现，不代表个人独立开发履历。

**适用范围**。当前版本适合个人学习、工程复现和本地产品演示。日期按北京时间、每天一个窗口、最多七天，候选有数量上限，费用按现有权益和当前可购单次票估算。没有替用户选择购买新套餐、保证具体难度线路或锁位。口语否定、多目标训练和少见术语仍有误解风险，部分专业建议依赖预先选择的章节。登录与会话用于演示，当前没有生产级身份、真实支付或线上部署。优先改进方向是教练复核、另采从未参与调试的自然提问、跨机型重复推理与延迟测量。
