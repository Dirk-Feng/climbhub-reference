# 交付验收矩阵

## 第三轮 · 2026-12-27

在独立目录从 GitHub 克隆 `codex/independent-climbhub`，确认 `2fb13304704d54c88b7db4d99a01cd6fc6e21e61` 和干净工作区。Linux x86_64、OpenJDK 21.0.8、Python 3.12.14、Node 24.22.3、Compose 2.40.3。重新安装应用依赖、构建 jar 和 Web，从空卷启动。使用同机的依赖缓存与镜像。见[终端摘录](evidence/round3/verification/clean.txt)。

`./demo doctor` 后执行 `TESTCONTAINERS_RYUK_DISABLED=true CAPTURE=1 ./demo test --yes`。该 Linux 环境的 Docker 使用 rootless 模式，两个测试类自行停止独立容器。常规 Docker Desktop 可保留 Testcontainers 默认清理方式。测试固定业务时钟和离线模式。所有 `--yes` 命令只在可丢弃的专用环境串行执行。

| 范围 | 核验对象及证据 | 结果 |
|---|---|---|
| 构建、迁移、单元 | Maven、vue-tsc、Vite、[SecurityIT](src/test/java/hub/SecurityIT.java)、[CheckoutIT](src/test/java/hub/CheckoutIT.java) | Java 单元 11 项，真实 MySQL 4 + 4 项，无失败或跳过。空库至 V14，另建 V6 库升级至 V14，保留历史余额及日报，历史订单不补发通知 |
| 本地交易 | [提交前异常](src/test/java/hub/CheckoutIT.java)、[外键异常](tests/market.py)、[跨店权益](tests/commerce.py) | 写入两事件后及写入前分别回滚。重试、重放、重复购买、历史售价与范围、乱序撤销、到期、评价失效通过 |
| 助手 | [原集](evidence/round3/agent/original-after.json)、[两策略对照](evidence/round3/agent/metrics-after.json)、[撤权](evidence/round3/agent/consent.json)、[上下文](evidence/round3/agent/context.json) | Python 43 项，离线策略分别 63/63 + 53/53。13 步授权回放跨两个 JVM。真实 Java 查询，供应商协议仅用替身 |
| 浏览器 | [全流程与截图](evidence/round3/screens/README.md)、[前台余额](evidence/round3/desk/after.json) | 390 × 844 手机、1366 × 860 和 1440 × 960 桌面。12 组业务步骤，另测 8 轮聊天、订单投递与 11 个前台检查点。主流程 228 次 200、活动隐藏后 1 次预期 404 |
| 并发、缓存与监控 | [双节点脚本](tests/market.py)、[审计和回执](evidence/round3/verification/observed.json) | 100 请求售 10 份，50 次同请求只发 1 张卡，跨店末次返回 200、409。共享 Redis 门控和 TTL 重试通过。两个 Prometheus 端点可读，三笔浏览器订单关联审计与双事件 |
| 总账与持久化 | [核对 SQL](tests/reconcile.py)、[停机前摘要](evidence/round3/verification/persistence.json) | 36 单、36 张卡、22 条到店、12 条撤销、70 条事件、70 份回执、35 条通知。含一笔早于 Outbox 的历史订单。先后滚动重启两台 Java，随后停止应用与三个中间件再启动，12 张表按主键排序的行数与摘要全部一致 |
| 隔离实验 | 在 `e628ef4` 分别运行 [perf](evidence/round3/verification/perf.txt) 和 [faults](evidence/round3/verification/faults.txt) | 各自重建数据。性能组 453 单、904 回执，故障组 19 单、36 回执。Redis 中断、Kafka 补发、两处强退、重复投递及 DEAD 重放均对账通过 |
| 复位 | [服务、入口与种子](evidence/round3/verification/reset.txt) | 验收副本停止，主目录运行 `./demo reset --yes`，两台 Java、网关、助手、前端和三个中间件就绪。三个 Web 入口均 200，2 主体、4 门店、1 历史订单、1 张卡、无到店或未清理会话 |

`test` 调用了 `eval`、`concurrency` 的核心流程，本次没有再以这两个短命令单独清库重跑。未接入外部模型、远程 Jenkins，也未实测 Apple Silicon 或真实手机。复跑方法和边界见[交付报告](ROUND3_DELIVERY.md)。以下保留上一轮验收，当时的版本号、总账和截图只适用于该轮。

---

# 第二轮历史验收

2026-12-26，北京时间。范围限 Dirk-Feng/climbhub-reference 的 codex/independent-climbhub，原 [PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1)。第一轮对照为 `174c950`，核心实验为 `c4eef96`，故障复跑为 `120e14a`。整栈干净验证版本为 `4a98c23`。实验的服务和驱动摘要见 JSON，后续修改见 [进度](PROGRESS.md)。独立的三种命令会各自重建演示库，不能用不同命令的订单号做关联。

全新目录从 GitHub 单分支克隆 `4a98c23`，工作区初始干净，运行 `TESTCONTAINERS_RYUK_DISABLED=true CAPTURE=1 ./demo test --yes`，退出码 0。Java 单元 9 项、独立真实 MySQL 4 项、Python 31 项，均无失败。12 组端到端断言，记录 229 个 API 响应，其中 228 个成功，1 个为治理隐藏后预期 404。滚动重启后总账含 34 笔订单、34 张卡、16 条到店、11 条撤销、66 条事件、66 条回执、33 条通知。历史演示订单 1 早于投递机制。

## 如何判断通过

下表的「实测」指真实本地服务、数据库或相应组件执行成功。单测、离线策略、供应商替身、未执行的边界另列。浏览器测试启动的是 Chromium，模拟 390 × 844 手机视口与 1366 × 860 桌面视口。所有业务记录均为虚构。对应路径以仓库为根。

| 核对项 | 实现与运行 | 直接证据 | 适用边界 |
|---|---|---|---|
| 第一轮业务延续 | 保留 V1–6 与原 Python/Java/HTTP 断言，实测 | tests/schedule.py、governance.py、commerce.py、visibility.py、[验收输出](evidence/verification/clean.txt) | 首轮的性能和能力描述为历史 |
| Java 分层、事务、SQL | 35 个主源文件，控制器、服务、领域与 mapper 参与调用，实测 | src/main/java/hub、[架构](ARCHITECTURE.md)、[JUnit 5](evidence/verification/junit5.txt) | 仍有旧查询和简单回执使用 Map，未加编译期模块约束 |
| 认证与撤销 | Security、过期、失败预算、跨实例退出、改密、停用与任命，实测 | SecurityIT、tests/governance.py、[coherence.json](evidence/performance/coherence.json) | 本机模拟登录，公网还需要 TLS、来源限流和正式身份体系 |
| 跨主体和数据范围 | 甲乙可用，丙只读，丁不可见，员工与账号分离，实测 | tests/commerce.py、[浏览器操作](evidence/screens/browser.json) | 一个门店一个登录账号，未细分轮班 |
| 排班、搜索、新鲜度 | 多段、跨夜、自然日覆盖、局部换线、临时闭馆和查询分页，实测 | ScheduleTest、tests/schedule.py、[推荐回放](evidence/agent/roundtrip.json) | 计划不代表现场。地图是本地相对位置图 |
| SQL 量化 | 1,000 馆、10,000 人、100,000 单，5 组结果一致，实测 | [a.json](evidence/performance/a.json)、experiments/database.py、scale.sql | 单线程 SQL 和客户端对照，造数库不承担外键测试 |
| Redis 和 Redisson | 版本、TTL、锁内复查、并发修改、坏值、不可用和恢复，实测 | [b.json](evidence/performance/b.json)、experiments/coherence.py | 等锁超时允许重复回源，未强杀锁持有者 |
| 商城与治理 | 创建、改价、库存、活动时窗、限购、隐藏与恢复，实测 | tests/market.py、[商城契约](MARKET.md)、[新业务流程](web/e2e.mjs) | 商品与活动各自有配额，售后规则有约束 |
| 交易幂等和异常回滚 | 同键 50 请求、不同键 50 请求、迟发外键失败、原号重试、加载丢包回执，实测 | tests/market.py、[支付恢复](evidence/screens/payment-recovery.png) | 即时模拟支付，无三方支付或预占 |
| 抢购与限流 | 双 JVM，100/200 人抢 10 份，最后一份跨实例竞争，Lua 阈值及到期重试，实测 | [c.json](evidence/performance/c.json)、[共享首测](evidence/performance/c-shared.json)、tests/market.py | 突发实验，含售罄业务响应，未做长稳或跨机压测 |
| 共享权益和撤销 | 锁卡，跨两实例竞争、重放、原店撤销和重算，实测 | tests/market.py 中 cross_store、tests/commerce.py、[对账](tests/reconcile.py) | 大会员的明细仍可能较多 |
| 评价、销售与到店 | 原核销店撤销后评价退出展示，营业额不变，实测 | tests/commerce.py、web/e2e.mjs、CommerceReports.java | 最终对账用事实表，不假定异步投影即时可见 |
| 新主体完整三端 | 从开户建两家店，店长排班发售，消费者找馆购买，异店核销、评价、撤销、再购和治理，实测 | [browser.json](evidence/screens/browser.json) 的 steps 与 newBusiness、[WEB](WEB.md) | 限本机 Chromium，未验证真机、Safari 和微信 |
| Kafka 两条链路 | 站内通知、门店日报、唯一回执、有限重试、DEAD 与重放，实测 | [d.json](evidence/performance/d.json)、[通知页面](evidence/screens/messages.png) | 单 broker，端到端至少一次投递，数据库效果幂等 |
| 故障注入 | Kafka 停机、DB 提交后发送前退出、消费提交后确认前退出、再均衡、重复、毒消息、人工重放，实测 | [faults.json](evidence/performance/faults.json)、[执行摘要](evidence/verification/faults.txt) | 未验证多机、磁盘损毁、无限长积压及灾备 |
| 多实例和降级 | 探活、轮询、网关在单机退出后连续读取、共享登录、权限、重启后核账，实测 | experiments/faults.py、coherence.py、tests/market.py --restart-check | 一台宿主机，Caddy 与 MySQL 均为单点 |
| JUC 与连接池 | 明细有界队列，汇总调用线程执行，串并行返回等价，实测 | messaging/EventConsole.java、[juc.json](evidence/performance/juc.json) | 未做线程池耗尽长测，统计和明细允许读取不同瞬间 |
| Agent 授权 | 两 JVM 共享短授权、过期、替换、伪造参数、越权读写、注销、忘记和跨用户隔离，实测 | GuideAccess、SecurityIT、[评测环境](evidence/agent/evaluation.json) | Python 端口信任本机，未建服务间 mTLS |
| Agent 多轮与纠错 | 框架和真实只读 HTTP 实测，模型决策离线。停车、距离、单位、撤销、偏好、日期、拒绝写入、实时排期复核 | [基线复现](evidence/agent/baseline-174c950.json)、assistant/test_regression.py、[63 例](evidence/agent/cases.py) | 首轮与新版可比公开子集 57 例。支持有限地点和单时窗，搜索最多 25 家 |
| 原生工具协议、安全与预算 | 真实适配器已实现。工具调用、纠正、超时、矛盾、撤销、恶意内容与结构输出使用合成响应验证 | assistant/test_runtime.py、[助手说明](AGENT_DESIGN.md) | 真实供应商调用 0 次，真实 Token、延迟、费用和语言泛化未知 |
| 可观测性 | 请求、审计、投影、节点指标和助手轨迹实测 | [采样](evidence/verification/observed.json)、[浏览器轨迹](evidence/screens/assistant-trace.png)、[运行面板](evidence/screens/operations.png) | 本地结构化日志与 Prometheus 导出，无长期时序库或告警平台 |
| 构建与自动化 | Linux、打包 jar、Testcontainers 临时 MySQL、Compose 真 Redis/Kafka、Vue 构建和 Playwright | [干净目录](evidence/verification/clean.txt)、demo、Jenkinsfile | 自托管流水线已提供，未提交到 Jenkins 执行。Mac 未实测 |
| 面试交付 | 设计、取舍、原始性能和复现命令已提供 | [面试](INTERVIEW_GUIDE.md)、[演示](DEMO_GUIDE.md)、[缺陷与恢复](BUG_AND_EXPERIMENT_LOG.md) | AI 实现，不能据此声明个人独立开发经历 |

## 追踪一笔交易

1. 读 browser.json 中 newBusiness.order 或 flashOrder，对照 observed.json 的 linkedOrders。浏览器主动丢包那一笔可能没有成功响应头，数据库记录仍在。
2. 由请求的 trace 对应 audit.trace_id 和 sale_events.trace_id，按 event_id 连接 event_receipts。消费日志中 project-sale 带 order、event、instance、duplicate。消息队列中只传事件号。
3. 对照两节点的 http_server_requests_seconds_count / sum、hikaricp_connections、climb_cache、climb_events、climbhub_promotion、climb_guide 前缀及 Kafka lag。HTTP 平均时间要看相同标签同一时间段的 sum 和 count 增量。重启后内存指标归零。平台事件列表按失败优先返回 100 行，历史完整检索可用 MySQL。
4. 交易和审核数据保留原始编号，截图只含虚构用户。演示 Bearer、会话编号和授权值不要复制到报告。项目没有凭证保险箱、自动归档或公网安全审计。

## 范围选择

明确采用 Caddy、宿主机应用加 Compose 中间件、Jenkinsfile、Micrometer / Prometheus、等价 HTTP 契约和 Python unittest。没有实现真实支付、微信登录、待支付锁库存、物流、外部导航、知识库和生产多机灾备。未授权收费调用，没有尝试使用当前对话或其他项目的凭据。已实现但未实测的部分集中在真实供应商、Mac 环境和远程 CI。
