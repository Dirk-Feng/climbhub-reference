# V2.1 进度

**待审查**　[PR #2](https://github.com/Dirk-Feng/climbhub-reference/pull/2) 保持打开，未合并。仅使用 `codex/agent-v2` 与本参考工程的独立数据。入口见[十节中文报告](V21_DELIVERY.md)、[体验指南](V21_WEB.md)、[独立实验](V21_EVALUATION.md)、[岗位学习路线](V21_INTERVIEW.md)。

- `9a76228` 保留 V2，`1090f00` 冻结 64 个新会话。首测 45/64，读题修复后 60/64。保留未授权、最近和时段歧义的 4 个失败。
- `37b4ef9` 修复模型选馆后的补查编号。第一次完整验收在浏览器快捷改期处失败，保留记录。`91cf78b` 恢复入口，在另一全新克隆串行跑完 [20 个阶段](evidence/v21/acceptance/progress.txt)。V1 两组 116/116。V2 两种检索的三策略均 119/120。未改变顶绳证据要求。
- 相同 27 题本地 Qwen 最终任务通过 23 → 27 → 27。严格工具决策且完成任务 19 → 23 → 14，分母均为 26 个有模型请求的会话。最终 12 个会话经过回退。不可把模型参与或程序恢复计作自主完成。
- `6897376` 仅更新 Arena 展示、数据投影与对应断言，使最终配对实验也可查看。Java、Python、训练安排和交易逻辑保持 `91cf78b`。复核命令为 `.run/venv/bin/python -m evidence.v21.verify`。
- 克隆后用 `./demo doctor`、`./demo up`、`./demo status`。下一步优先新增未见的多门店偏好测试、由专业教练审查教材、在 Mac 上评估真实模型的超时比例。

# V2 进度

**交付阶段**　[PR #2](https://github.com/Dirk-Feng/climbhub-reference/pull/2) 等待审查，保持未合并。[交付报告](AGENT_V2_DELIVERY.md) · [复跑命令](README.md) · [首测与修复后对照](AGENT_EVALUATION.md)。当前代码从 `codex/agent-v2` 克隆后执行 `./demo doctor`、`./demo up`、`./demo status`。归档核对用 `.run/venv/bin/python -m evidence.v2.verify`。

- 6be7505 是 V2 专项整栈验收点。0bedc73 为最后的 Python 代码补丁，修复共用场地礼仪和指代。带模型依赖的 76 项 Python 通过，无权重环境 75 项通过、1 项跳过。已复跑浏览器、5 个直接网关请求和全部 392 条场景配置。
- 初始留出三种离线策略各 45/51，后续各 50/51。最后一次全题复跑中动态、全量各 119/120，按需发现 118/120。保留顶绳证据不足和一次查馆超时，单独复跑超时题三个策略均通过。后续建议新增独立样本、请教练复核并在 Mac 真机测延迟。外部模型未调用。

- 5306792 已隔离长期偏好和按时段权益。c4022be 完成第一条 V2 对话闭环。真实 user1 经网关追问城市、排三场、改第三场、撤预算、增加停车及撤权恢复通过；da2c48b 完成 Web 主视图，57f3ac5 接入神经检索；MCP SDK 实测三工具与直接调用相同。后续复核留出集、模型、持久化及干净环境。
- ea3bf78 后在 V1 原 jar 重跑 [116 例](evidence/v2/baseline/v1.json)，两策略各 116/116。V15 偏好迁移和只读权益扩展编译后，SecurityIT 和 CheckoutIT 合计 8/8，V1 单元 11/11。命令见 README。
- 基线：远端 main 为合并 PR #1 的 757559f，已推 v1.0.0。新分支 codex/agent-v2，无 main 写入。V1 Python 原测试 43 通过，三个 Compose 服务健康。启动用 ./demo doctor 和 ./demo up。
- 冻结：3255efd 检索 72 题，c99e0f4 任务 120 例。bbd6905 已接入首批本地章节和 BM25。开发期间仅在开发集迭代，保留第一次留出结果。
- 97e3641 与 002e720 已分别封存首次留出。Agent 三策略均 45/51，精排 Recall@5 提升但更慢且首条排序变差。7f53281 干净环境重建中文索引与精排权重。169c951 浏览器独立看板与 13 轮交互。
- 190be99 从 GitHub 新克隆启动，默认无密钥浏览器旅程通过。集成脚本修复重复进入 httpx 上下文后通过跨 JVM 隔离、商家换线、只剩一次需补 88 元、时间卡到期边界、重启与删除。f2d922e 已修复否定范围与决策约束。Qwen 单题首测降级，复测三种策略均未降级。MCP 三工具在启用本地向量时同样等价。
- 独立克隆 bcfe244 的 ./demo test --yes 已通过 11 项 Java 单元、8 项独立 MySQL、未装可选权重时 74 项 Python 中跳过 1 项。V1 两组各 116/116，已比对四个冻结文件摘要。两套浏览器脚本通过。随后完成前台 11 个检查点、竞争、滚动重启、36 单及 70 条回执对账。整栈重启后 12 张表摘要一致，命令退出 0。
- db6ec90 补充筛选后的候选属性与两场冲级安排，6bb15a8 补时间卡判分器，并复核既有正例。带检索依赖的 75 项 Python 通过。10 份对话归档与 864 次检索记录独立审计通过。1060758 保存另外四个真实 Qwen 样本，两次回退。
- 分支已推，已建 [PR #2](https://github.com/Dirk-Feng/climbhub-reference/pull/2) 保持未合并。6be7505 已用 Chromium 重核 24 条检索和 82 条 Agent 汇总，在 GitHub 独立副本执行 CAPTURE=1 ./demo v2-test --yes 已退出 0。13 轮浏览器对话，跨 JVM 集成前后共重启一次整栈。a788412 已交付面试练习。2040660 归档专项验收。主副本已恢复初始演示数据。外部生成服务和 Mac 真机未测。

# 第三轮进度与恢复入口

上轮交付 `6df6831`，本次接手时原 PR #1 与分支均为 `5da2104`，初始工作区干净。第三轮只写 `codex/independent-climbhub`，完整保留历史实验与负面结果。下文第二轮、第一轮为历史快照。

1. [助手复现记录](evidence/round3/agent/before.json) 来自已运行的基线双 JVM。先后在两个实例查询，撤权再清空条件后仍有 my_passes 成功调用。省略逗号丢失预算 50 元，错误推荐 88 元馆。复现脚本仅在基线使用。
2. 接手核对原 PR #1 与分支均为 `5da2104`。检查差异仅涉及进度、复现和冻结评测。独立导出该提交，双 JVM、真实中间件、六月固定时钟、原种子、离线运行。运行 `.run/venv/bin/python -m evidence.agent.challenge_baseline`，[53 例首测](evidence/round3/agent/initial.json) 两种策略均 40/53，[原有 63 例](evidence/round3/agent/original-before.json) 均 63/63。仅复制新增统计驱动，运行 `.run/venv/bin/python -m evidence.agent.round3 --measure`，[全轮计数](evidence/round3/agent/metrics-before.json) 均 103/116。没有修改案例与评分。
3. `1075d4d` 冻结评测。`43b0de2` 增加交易验证。独立 MySQL 运行 `mvn -Dtest=CheckoutIT test` 四项通过。验证 V6 旧库升级、提交前两条事件已存在时抛业务异常、重试与重放，补测跨日三次核销的两种撤销顺序及次卡与时间卡到期边界。原有外键失败测试发生在 Outbox 之前，保留并修正其输出说明。
4. [旧版核销复现](evidence/round3/desk/before.json) 验证换人选错编号和回包丢失后重复扣减，`5b68cce` 以操作员、门店、会员、卡和请求号恢复，`CAPTURE=1 python3 tests/desk.py` 已在 Chromium + 两节点通过 [11 个检查点](evidence/round3/desk/after.json)，包括两个请求同时等锁。
5. `6495ebe` 改进授权、数量识别、取消与更正，独立预跑 116 例两种策略均通过，13 步跨节点授权通过。`475f5c2` 合并同版本缓存回源、事件排序索引、订单关联查询、UTC 时延和重复日报实验。所有重建命令限可丢弃的本项目专用环境，必须串行。
6. `e628ef4` 整合浏览器和统一入口，独立副本运行 `./demo perf --yes`，双节点、真实 MySQL、Redis、Kafka 对账 453 笔订单、904 条回执。旧版 / 新版 24 并发过期时 SQL 中位数为 24 / 3，P95 略升。20 万条事件排序由扫描全表降到反向读取 100 行，见 [性能](PERFORMANCE.md)。同一副本另行重建后 `./demo faults --yes` 通过，[19 单与 36 条回执](evidence/round3/verification/faults.txt)对账通过。
7. `84f61fd`、`479ca43` 配置模型预算、协议替身和批量比较，`2ddc3f7` 完善商品、营业日历、票夹和前端权限。新增商品门店批量写入、缓存异常后重试、全栈持久化检查、口语跟进探针。主目录 `mvn test` 11 项通过。
8. 在 GitHub 独立克隆 `2fb1330`，`./demo doctor` 通过。执行 `CAPTURE=1 ./demo test --yes`，11 项单元、8 项真实 MySQL、43 项 Python 通过。两套策略均[116/116](evidence/round3/agent/metrics-after.json)，对照四个脚本的摘要相同。
9. `6cfaf88` 归档独立故障实验。[浏览器记录](evidence/round3/screens/README.md)中三端旅程、订单联查、11 个前台检查点及两节点 Prometheus 关联通过。
10. `cf22646` 归档同口径评测和三端截图。干净副本[最终退出 0](evidence/round3/verification/clean.txt)，36 笔订单、70 条事件与回执完成对账。两次滚动重启后再执行整栈停启，[12 张表](evidence/round3/verification/persistence.json)按主键排序的摘要一致。
11. 停止验收副本。主目录 `./demo reset --yes` 和 `./demo status` 通过，[三端 200、服务健康及种子计数](evidence/round3/verification/reset.txt)。当前可直接开展[现场演示](DEMO_GUIDE.md)。从全新环境可运行 `./demo doctor`、`./demo up`，其余重建命令见[复测说明](ROUND3_DELIVERY.md#13-mac-启动与复测)。

**交接结论** · 第三轮本地验收完成，原 PR #1 保持打开。代码验收后仅提交证据与文档。当前最新提交见 `git log -1 --oneline` 及 PR 顶部。未验证真实供应商、Mac M3、真机与远程 Jenkins。后续可按[验收矩阵](ACCEPTANCE.md)在 Mac 上复核，另采集未参与开发的对话做人审。

---

# 第二轮进度与恢复入口

仓库 Dirk-Feng/climbhub-reference，分支 `codex/independent-climbhub`，[原 PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1)。保留第一轮 `174c950` 与全部历史，main 的基线为 `0218006`。没有合并、强制推送或向其他项目写入。最终代码检查点为 `4a98c23`，之后的提交只更新文档和实测证据。最新 Git 标识可用 `git log -1 --oneline` 核对，避免自引用。

## 完整清单

- [x] M0 核对本地、远端、PR、首轮 12 个主类和 V1–6。冻结 [助手缺陷回放](evidence/agent/baseline-174c950.json)。
- [x] M1 控制器与服务拆分、Spring Security、会话撤销、角色与主体、MyBatis 批量与 SQL 分页。
- [x] M2 Redis 版本缓存、Redisson 跨进程回源、共享会话、Caddy 双节点与可用性。
- [x] M3 商城、配额、限购、Lua、同步发卡、双事件、回执、通知、日报与失败重放。
- [x] M4 Agent 研究、运行时、动态工具、只读授权、多轮摘要、结构输出、流式、安全与离线评测。真实供应商未调用。
- [x] M5 三端浏览器操作、全新主体两家店、核销撤销、评价治理、支付回包丢失恢复、手机与桌面证据。
- [x] M6 JUnit、MockMvc、Testcontainers、Python、Playwright、真实竞争、压测、故障、监控、可执行自托管 CI 入口。
- [x] M7 独立代码审查、冷启动修复、干净克隆、[验收矩阵](ACCEPTANCE.md)、面试材料、更新原 PR。

## 本轮关键提交及验证顺序

| 提交 | 交付与核验 |
|---|---|
| f43847e | 复现停车与距离问题，隔离中间件和 Caddy |
| ee49db9 | 登录与权限、查询批量化、配额交易、消息和投影 |
| 42bc162 | 可控状态图、FastAPI、模型适配、评测 |
| 21e551e | 三端接入商城、治理、消息和轨迹 |
| 0313e60 | 真实 SQL 数据生成、坏信封隔离、进程退出脚本 |
| c4eef96 / 542c4ba | `./demo perf --yes`，A、B、C、D、JUC，453 笔支付、453 张卡、904 个事件、904 条回执。全过程见 [实测](PERFORMANCE.md) |
| 120e14a | `./demo faults --yes`，停机、强退、毒消息和恢复，19 笔订单和 36 条回执核对。V4 种子早于消息机制 |
| 9e30799 | 数量追问与单位修复，独立目录发现未上架活动的旧状态断言失效 |
| 5731fe5 | 先断言未公开，再上架验证 LIVE 和真实交易。冷启动首次业务请求超时，重试端到端及重启通过。JUnit 5.14.3 单独跑 9 项通过 |
| 4a98c23 | 真实查询就绪检查、跨浏览器审计与消息指标取证。全新 GitHub 克隆运行 `CAPTURE=1 ./demo test --yes` |

## 当前核验与重跑

独立 checkout 未借用原工作区的源码、构建产物、虚拟环境、node_modules 或 Caddy。共用 Linux 宿主机、Docker 镜像缓存、系统工具链与包缓存。云端 Maven 外部代理与 JDK 路径由本机工具环境提供。Testcontainers 用 `TESTCONTAINERS_RYUK_DISABLED=true`，测试显式停止自己的 MySQL。未使用 H2、模拟数据库或模拟消息中间件替代验收。

- [干净命令记录](evidence/verification/clean.txt) 与 [两次早期失败](evidence/verification/initial-failures.txt)。默认 Jupiter 6 的 9 项 Java 单测、4 项独立真实 MySQL、31 项 Python、63 例离线双策略、12 组浏览器操作、SQL 核对及重启结果可逐项复查。最后核对 34 笔订单、34 张卡、16 条到店、11 条撤销、66 条事件、66 条回执和 33 条通知。
- [原始观测](evidence/verification/observed.json) 和 [浏览器 HTTP 记录](evidence/screens/browser.json) 可用相同 trace 对照请求与订单。首轮版本的截图和样本可在历史提交查看。
- 在本机按 [README](README.md) 执行 `./demo doctor`、`./demo up`、`./demo status`。在本工作区使用忽略目录中的工具时，先 `source .run/env`。完整演示见 [路线](DEMO_GUIDE.md)。
- 后续可单独运行 `./demo eval --yes`、`./demo concurrency --yes`、`./demo perf --yes`、`./demo faults --yes`。这些命令各自清空本参考项目专用卷，不能同时运行。

未实测真实模型、Mac、真机或远程 CI。无付费授权、真实支付或生产部署。已知局限包括单机单副本、工具和候选上限、有限的中文理解、热点超时多次回源及访问深页的额外成本。详见 [缺陷与实验记录](BUG_AND_EXPERIMENT_LOG.md)。下方第一轮记录为历史，对当前状态和命令请以上文、README 与验收矩阵为准。

---

# 第一轮历史记录


仅记录本参考仓库。基线 `0218006`，任务分支 `codex/independent-climbhub`，目标 `main`。[PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1) 已创建，交付时处于打开、未合并状态。分步提交与实际验证如下。

| 检查点 | 已完成 | 当轮实测 |
|---|---|---|
| `70d2881` | 独立 MySQL、权限、公开查询、营业规则、前端找馆和 Python 初次读取 | V1–V4 从空库迁移，Java→MySQL 与 Python→Java 取数，跨主体拒绝、临时闭馆覆盖换线 |
| `36052c3` | 订单、会员、发卡、核销、撤销、对话桥接 | 真实 InnoDB 最后一次并发、同键重试、故障回滚 |
| `59ac8b7` | 主体治理、人员、审计、评价统计 | 换任保留店账号，旧会话失效，停用及分级恢复，评价失效，跨店对账 |
| `94c4c2f` | 三端 Vue 工作流 | npm 构建，390 和 1320 像素视口检查 |
| `ebf790f` | 只读助手、工具适配和脱敏轨迹 | 离线模型与真实业务接口，五轮推荐甲、乙、甲、乙、乙 |
| `9799984` | 增加统一启动、浏览器、同价变更保护、读卡范围及竞争回归 | 见下方证据 |

## 可恢复命令

根目录先执行 `./demo doctor` 与 `./demo up`。查看 `./demo status`，停止用 `./demo down`。依赖、演示账号与体验路线见 [README](README.md)。`CAPTURE=1 ./demo test --yes` 删除并重建本项目专用卷，自动构建和回归。验收后要回到初始演示可用 `./demo reset --yes`。单项复测使用同一套固定时钟演示，不要并发执行会改相同业务数据的套件。

| 验证 | 命令或证据 |
|---|---|
| 营业计算 | `mvn test` 和 `python3 tests/schedule.py` |
| 账户、审计、隐藏门店及恢复 | `python3 tests/governance.py` 和 `python3 tests/visibility.py` |
| 交易、并发、撤销与对账 | `python3 tests/commerce.py`，仅测基础链路可加 `--core` |
| 模型适配与工具异常 | `python3 -m unittest discover -s assistant -v` |
| 固定时钟的跨语言回归 | `python3 evidence/agent/regression.py` 和 [公开数据复查、工具轨迹与回答](evidence/agent/roundtrip.json) |
| 三端浏览器 | web 下 `CAPTURE=1 npm run e2e`，见 [流程与视口记录](evidence/screens/browser.json) |

## 独立审查与修复

- 固定店账号换任后，旧审计姓名会跟随新店长变化。V5 在操作当时保存姓名，测试核对换任前后同一行完全相同。
- 缺模板且只有半天临时闭馆时，旧月历会把整天显示为关闭。已按临时区间并集判断，补测局部和全天。
- 检查支付与核销行锁、幂等唯一键、卡范围查询和评价流程。发现同价改变权益可能沿用旧页面提交。V6 增加版本校验。首次完整测试捕获 SQL 未更新版本，修复后复跑旧版本的编辑和支付拒绝用例。
- 助手曾误读跨上午和下午的时间、带符号预算。补充解析和澄清，增加工具总超时、禁用本机读卡重定向与代理。前端已修正账号切换后授权状态、从助手跳转的目标日期、临时凭证展示和首轮过滤请求。

交付前已运行 `./demo reset --yes` 并重新检查。初始数据为两个主体、四家门店、一笔次卡订单、零到店、零登录会话。三端及服务健康检查通过，离线助手再次推荐甲。

## 代表页面

[手机找馆](evidence/screens/explore-mobile.png) · [详情](evidence/screens/detail-mobile.png) · [推荐](evidence/screens/assistant.png) · [票夹](evidence/screens/wallet.png) · [桌面找馆](evidence/screens/explore-desktop.png) · [核销](evidence/screens/merchant.png) · [营业维护](evidence/screens/schedule.png) · [对账](evidence/screens/ledger.png) · [平台](evidence/screens/platform.png)

## 验收结果和限制

- **实测通过**　[完整输出与空库迁移](evidence/acceptance.txt) 已省略本机路径。Linux x86_64、JDK 21.0.8、Maven 3.9.11、MySQL 8.4.13、Node 24.22.3、Python 3.12.14、Chromium 156。六份 Flyway 迁移、4 项 Java 单测、13 项 Python 测试、5 组三端 Playwright 流程、全部 HTTP 与 MySQL 断言通过。两个独立请求返回 200 和 409，余额 0、有效流水 1、总流水 1。复测另一家店赢得竞争，数据库断言相同。停止重启前后订单均为 16 笔，模拟金额合计 2976 元。
- **仅离线验证**　助手由模拟模型选择工具，Java、Python 服务和数据读写均实际运行。超时、无效参数和矛盾输入含故障注入。真实模型适配器只做协议替身测试。没有真实模型用量或效果数据。
- **未验证**　未调用付费服务，未在 macOS Apple Silicon 或其他浏览器实机复测。Flyway 运行时提示其 MySQL 验证版本止于 8.1，本次在 8.4.13 实际迁移成功。真实模型另见 [单独验证命令](assistant/README.md)。
- **已知边界**　适用于本机单实例。公开查询最多返回 50 家，前台一次最多返回 50 名会员，运营报表按全部历史汇总。中文助手主要支持单城市、单日、单段时窗，复杂表达可能需改问。没有现场开放确认或逐条线路库存，分次查询之间可能有新变更。没有已知阻断本轮体验的缺陷。真实支付、课程等扩展没有实施。
- **下一步**　复核 PR 时先看 [三项设计取舍](DESIGN.md)、[并发验证](tests/commerce.py) 和 [助手回放](evidence/agent/roundtrip.json)。若更改排期、权益或工具协议，优先从空库重跑上述命令。独立分支交付，保留合并决策给仓库维护者。
