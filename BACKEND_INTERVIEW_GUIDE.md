# 从一个请求开始学后端

本工程适合拿来下断点、制造失败、核对数据库。下列练习需要学习者本人完成。履历中应说明是独立参考工程、虚构数据和本机测量，区分读懂已有实现、亲手改动和亲自运行。每节的命令都以 [README](README.md) 的隔离配置为前提，重建会清除本实例的数据。源码路径相对于 [hub](src/main/java/hub)。实测分位数、样本分布及负收益集中在[容量报告](CAPACITY_REPORT.md)，通过与失败见[验收](V1_1_ACCEPTANCE.md)。

## 1 · Spring 事务与同价改权益

一家店把五次卡改成三次，价格不动。旧的价格校验无法表达买家确认了哪一版条款。把核对逻辑只放在浏览器会留下并发窗口。普通购买现在在代理内查同号原单，锁定商品，校验版本与金额，再写库存、会员、订单、卡、范围、两条事件和审计。重放已成交的单子优先，历史请求可以没有 revision。换商品、金额或活动则冲突。

在 [CommerceCheckout.ordinary 和 issue](src/main/java/hub/CommerceCheckout.java) 的 replay、sell、copyScope、events.record 处暂停。运行 `mvn -Dit.test=CheckoutIT verify` 看提交前回滚。追问常见于已写入事件后抛异常是否会产生通知。检查中继连接能否在提交前看见事件，再解释代理和自调用。练习在复制范围后主动抛错，验证库存和所有派生事实都回退，再从另一 JVM 同号重试。勿把模拟支付的本地原子性推到真实支付网关。

## 2 · 扫描、隔离与游标

会员搜索曾把 10,000 条历史和卡券一起返回，实测 2,097,336 字节。只在页面隐藏详情依然要读取和序列化。现在 [CommerceMembers.search、cards、visits](src/main/java/hub/CommerceMembers.java) 把同号身份消歧和明细加载拆开。流水用 (member_id,id)，卡用订单号，稳定向前翻页。姓名子串仍会扫描候选。

断在 [CommerceStore.memberVisits](src/main/java/hub/CommerceStore.java)，核对 before 与上页末项。跑 `./demo perf --yes` 比较计划的 rows × loops、回表和响应字节。追问为什么不用 OFFSET 任意跳页。让前台在第一页加载后新增一笔到店，再查看第二页是否重复。单个 REPEATABLE READ 无法把两次 HTTP 固定在同一快照。练习对相同索引分别使用深 OFFSET 和锚点，独立量出翻页方式的差异。

## 3 · 缓存一致性与时钟

周三临时闭馆时，旧的 OPEN 结论立刻失效。旧方案已有版本键，本次将写入也纳入并发控制，要求读出的版本与正文匹配。[Operations.beginEdit](src/main/java/hub/Operations.java) 条件递增整店版本，提交后新读只接受新版。缓存排班输入，在请求时计算营业状态。缓存最终答案会引入时钟和权限维度。

在 beginEdit、[VenueCache.read](src/main/java/hub/VenueCache.java) 断点交替提交两个表单。V1 夹具两次 200，检查新实现拒绝的那次是否留下审计。追问删键后旧请求能否回填。画出旧读、新写提交、旧读回填的顺序。练习给特殊营业日增加跨午夜边界测试，同时保留前日延续与当日 16 段共存的用例。

## 4 · 分布式锁的适用范围

一个热点版本刚过期，若所有线程排队拿锁，数据库少做几次查询也可能让尾延迟上升。读 [VenueCache.one 和 rebuild](src/main/java/hub/VenueCache.java)，看进程内 future、150 ms 争锁、3000 ms 租期、二次 GET 和 200 ms 本地等待。对照实现只保留进程内合并。两种方案都接受同版本的重复回源。

在 `experiments/hotspot.py` 的每轮过期后统计 24 个请求一共触发了多少组三条快照查询。追问持锁 JVM 暂停超过租期怎么办。缓存回填依赖版本隔离，资金和权益操作还要有数据库裁决。练习只在隔离测试双写两个版本并交换写回先后，确认读取不倒退，再观察等待者的连接占用。

## 5 · 抢购、限购和最后一件

先跑 `./demo concurrency --yes`，再读 [CommerceAdmission.guarded](src/main/java/hub/CommerceAdmission.java) 和 CommerceCheckout.campaign。DIRECT 是实验对照。受控路径先计数，再限制每节点同时进入交易的数量，售罄快判由真实 SQL 完成。锁定活动后还要重看时钟、买家名额和库存。唯一名额槽位约束与条件 UPDATE 负责兜底。

断在尝试获取许可、lockPromotion 和 claim。对照 100 人和 200 人争 10 张票的有效订单与售罄数。追问 Redis 不通能否仍不超卖，窗口计数达到 301 时为什么还允许原单重放。练习把每人限额改为 2，验证第三个槽位被数据库拒绝。HTTP 请求吞吐、有效交易 TPS 和被拒请求速率应分别报告。

## 6 · Kafka 与可恢复日报

旧领取者迟到可能把新发送的 SENT 改回 PENDING。读 [EventStore.claim、published](src/main/java/hub/messaging/EventStore.java) 和 [ReportRecovery](src/main/java/hub/messaging/ReportRecovery.java)。租约版本防旧回写，消费回执防重复应用。故障点包括发送前、投影提交后 offset 确认前。重建要在同一个日报行锁上划清已入账和未入账，旧种子交易另算。

跑 `mvn -Dit.test=MessagingIT verify`，在 published 的更新行数和回执写入后暂停。用 `./demo faults --yes` 检查重平衡后接管。追问为什么 acks=all 仍要去重，单副本丢盘会怎样。练习让同一 REPORT 重复到达，在执行完日报重建后再投一次，验证累计不变。不要用生产者幂等推导跨数据库的恰好一次。

## 7 · 两家店如何结束同一笔未决核销

V1 的拒绝响应丢失后可出现 409、404、409。丢弃本地编号会掩盖仍在等锁的原请求。读 [CommerceRedeem.decide](src/main/java/hub/CommerceRedeem.java) 和 [前台逻辑](web/src/workspace/redemption.ts)。同一卡锁串行核销、取消和撤销，拒绝可重试，取消形成终态。代理返回后才把拒绝映射为 HTTP 409。原请求若成功，取消返回真实流水。

用 `CAPTURE=1 ./demo test --yes` 的 tests/desk.py 观察两个独立连接在 data_locks 排队，断在 lockCard 与 store.decide 之间。追问查询 404 能否证明没有扣，为什么只给请求号建唯一索引还不够。练习调换两次请求的顺序并查余额、首次激活、有效流水、评价资格和同号不同卡的拒绝。撤销属于已成功流水的另一笔业务操作。

## 8 · Java 21 的并行代价

列表和总数可在相邻快照返回。精确订单联查必须在同一快照。读 [BoardWorkers.read、aggregate](src/main/java/hub/messaging/BoardWorkers.java)，分别追踪 serial、pool、virtual 的任务提交、超时、队满与 finally。父请求执行列表，聚合只显式传递 traceId。虚拟线程用信号量保护数据库，线程池用有界队列。总数暂时不可用时返回 partial，不能显示为零。

看 [1、6 并发轮换测试](CAPACITY_REPORT.md#java-21-看板读并发)。6 并发时三个模式的 P95 分别为 913、579、420 ms，单并发下串行 P99 最低。追问 CompletableFuture.cancel 是否肯定中止 JDBC、为什么 @Transactional 不会自动传播。练习在 BoardWorkersTest 注入慢聚合，同时证明后续请求没有继承前一个 trace。比较尾延迟、CPU、连接占用，避免仅凭线程数选择实现。

## 9 · 观测与容量

从 [AccessPolicy](src/main/java/hub/security/AccessPolicy.java) 的 X-Request-Id 跟入 [SqlTiming](src/main/java/hub/SqlTiming.java)、MOCK_PAY 审计与消费回执。订单号适合定点日志，放入 Prometheus 标签会为每笔订单新建时间序列。Python 读请求保留父追踪号并获得新的 Java 请求号。

用 [observe.py](evidence/verification/observe.py) 和 [soak.py](experiments/soak.py) 查一次成功操作和一段负载。追问单次监控采样看不到连接等待，能否说明从来没有排队。练习故意让缓存失效并对齐 SQL 次数、等待量、P99 和 GC。窗口中混合多类操作，P99 需要结合慢请求路径分析，不能把几个分组 P99 相加。

## 10 · 从单体到多实例

网关后两台 Java 共用业务事实。不能把已登录用户、库存、会话撤销或待办领取存在单个 JVM。当前的一次交易可以在本地提交。把发卡移到远端后，必须接受扣完库存发卡超时、发卡成功响应丢失、补偿时权益已消耗等新情况。

从 [GuideBridge.invoke](src/main/java/hub/GuideBridge.java) 的授权创建、发送、流读取和 finally 追到 Python 只读调用。运行故障实验，检查六个请求占住助手后第七个是否快速降级，同时保留直接交易。追问哪些服务能先拆，比较通知读模型、Saga 补偿与 TCC 预留。练习画出断网、重复确认与补偿失败的恢复表，再决定是否值得引入远程事务。双 JVM 共用一台主机，不能据此承诺跨机可用性。

## 技术栈与证据边界

| 技术 | 在本工程的位置 | 验证性质 |
|---|---|---|
| Java 21、Spring Boot 4.0.5、Spring MVC、Spring Security、Spring 事务 | Auth、AccessPolicy、Checkout、Redeem、Operations | 核心业务实际使用 |
| MyBatis 4 starter、JdbcClient、MySQL 8.4 InnoDB、HikariCP、Flyway | 交易写入、读模型、真实升级与并发 | 核心业务实际使用 |
| Redis 7.4、Spring Data Redis、Redisson、Lua | 版本读、热点合并、活动准入 | 核心业务实际使用 |
| Apache Kafka 3.9.1、Spring Kafka、Outbox、回执 | 通知、日报与恢复 | 核心业务实际使用 |
| HttpClient、FastAPI、Pydantic、httpx、LangGraph、本地离线策略 | 跨进程助手和限权只读查询 | 核心业务实际使用 |
| Vue 3、TypeScript、Vite | 岩友、商家、平台三个入口 | 核心业务实际使用 |
| Maven、Surefire、Failsafe、JUnit Jupiter、Mockito、MockMvc、Testcontainers、Playwright | 构建、单元、独立 MySQL 和真实页面 | 工程基础设施实际使用 |
| Docker Compose、Caddy、Actuator、Micrometer、Prometheus 文本导出、结构化日志 | 本地多进程、网关与指标 | 工程基础设施实际使用 |
| CompletableFuture、有界 ThreadPoolExecutor、Java 21 虚拟线程、PyMySQL、redis-py | [消息看板、存储引擎查询、缓存和端到端对照](CAPACITY_REPORT.md) | 可选实验实际运行 |
| Jenkins、GitHub Actions 手动工作流 | 只读仓库权限、分层执行 | 仅提供实现或配置，未连接远端执行器 |
| Saga、TCC、多机副本与独立部署、专用时序数据库和分布式追踪后端 | 架构演进 | 仅进行设计讨论 |

Spring Boot 的默认测试依赖是 Jupiter 6，沿用 JUnit 5 编程模型。Mockito 和 HTTP 故障替身只能说明测试边界内的行为。Prometheus 格式的真实导出不能证明已运行长期抓取、告警或 Grafana 服务。多实例在同机，未验证跨机网络分区。

### 如何把复现转为自己的经验

从 [验收矩阵](V1_1_ACCEPTANCE.md) 任选一条成功和一条失败路径，先不看实现写出你预期的最终行数，接着抓一次真实 SQL 或追踪，最后改变一个变量重跑。能解释为什么数据库结果与预期一致、什么故障仍会违反假设，才适合写成个人经历。可以在自己完成后表述为“在本地双 JVM 参考系统复现同卡核销与取消竞态，通过行锁、同号校验和事务内审计核对两种顺序下的扣减结果”。数字应附机器、数据规模、提交和原始样本，不能把模拟支付、离线模型或同机并发写成真实客户流量。

## 11 · 八个工作线程，为什么有人等了二十秒

**复现时先把请求拆开。** 八个闭环工作线程也会遇到 Kafka、数据库、JVM 编译器、容器管理和抢购事务同时争用资源。第一个持锁者停顿时，后面的等待会被放大。即使已提交，用户仍可能收不到结果。

[历史长测](evidence/v1.1/performance/soak.json.gz)只记录了三条超过 20 秒的总时长。另一次[开发抢购预热](evidence/v1.1.1/after/)中，编号 `56530e10-d9a0-4ab7-b7a7-8d0c592f6bb4` 的成交在 6.29 秒已准备好响应，过滤器在 19.59 秒才退出，客户端等了 20.82 秒。这是两个不同场景。断在 [Diagnostics.beforeBodyWrite 和 open 的关闭回调](src/main/java/hub/Diagnostics.java)，用 `python3 evidence/v1.1.1/summarize.py after` 检查数据。练习从首部、spans 和 GC 日志分别找出能解释和仍无法解释的区间。

## 12 · 两个 Java 进程为何一起消失

健康检查与业务共享 servlet 工作线程。旧探针还共用 MySQL 连接池和数据库。两个实例都等不到查询结果时，单次超时即可使两台实例同时失去转发资格。旧版 21 次 503 都有 [Caddy 的无上游事件](evidence/v1.1/logs/soak-gateway.jsonl)。新策略仍可能在进程可达但下单无法取连接时返回 503，此时可从响应头识别处理节点。

运行 `./demo gateway --yes`，断点查看 [Health.live 与 health](src/main/java/hub/Reference.java)，对照 [两种配置的原始记录](evidence/v1.1.1/gw2/gateway.json.gz)。练习分别统计停机确认后七秒、JVM 重启中和恢复预热后的成功率，说明为什么停机期切换成功仍不等于滚动期间无错误。

## 13 · 如何区分缺连接和长事务

先看各节点 Hikari 活跃、空闲、等待、获取超时增量，再从 [CommerceCheckout.campaign](src/main/java/hub/CommerceCheckout.java) 的 lockPromotion 和事务提交找出等待链。若活跃接近上限且有排队，继续查持有连接的人在做什么。一个人在执行、十个人都拿着连接等这一个人时，池压力可能只是行锁的结果。begin 还包含会话初始化，不能把它全算成取连接。

运行 `./demo contention --yes`，从[开发样本](evidence/v1.1.1/after/)选一次预热和一次稳定组，计算 txend 减 locked，再对照 Innodb_row_lock_time。练习解释为什么并发请求的累计锁等待会超过这一组实际运行时长。

## 14 · 扩线程或连接为何可能降速

更大的池会让更多任务同时进入数据库，也可能制造抢锁、调度和缓存竞争。虚拟线程省去一部分阻塞的平台线程成本，不能替代连接和内存上限。看板并行还要处理部分任务失败，合并结果有额外开销。

看 [BoardWorkers](src/main/java/hub/messaging/BoardWorkers.java) 里选择串行、线程池和虚拟线程的分支。运行 `python3 evidence/v1.1/summarize.py` 复算[看板对照](evidence/v1.1/performance/juc.json)。练习先按 P50，再按 P99 各选一次方案，指出单并发和六并发的选择为何不同。

## 15 · 限流能保护谁

全局信号量把某些排队留在进入事务之前。按活动分桶可让其他活动有机会进入，代价是可能出现桶冲突和额外排队。Redis 计数也有网络成本，快速返回限流不能算成交。普通购买、找馆和前台核销在混合实验中的尾部与错误更能说明保护效果。

对照 [BearerFilter.route](src/main/java/hub/security/AccessPolicy.java) 与 [CommerceAdmission.guarded](src/main/java/hub/CommerceAdmission.java)。运行 `./demo contention --yes`，按 [实验定义](HOTSPOT_ENGINEERING.md) 单列混合组的 pay、verify、list。练习比较每个策略三轮的准入等待、普通请求成功率、有效成交率和入口拒绝率，保留最差一轮。

## 16 · 不超卖就够了吗

不超卖也可能少卖、重复发卡、限购者收到错误原因或旧订单无法重放。库存扣减、会员归属、订单、适用范围和两条 Outbox 事件要同事务落库。会员复用与新订单的取键方式不同。检查 [CommerceStore.ensureMember、issueOrder、issueCard](src/main/java/hub/CommerceStore.java)，再断在 [CommerceCheckout.issue](src/main/java/hub/CommerceCheckout.java) 的 copyScope 处。

运行 `CAPTURE=1 ./demo test --yes`，追踪 [CheckoutIT.abortAfterBothEventsThenRetryAndReplay](src/test/java/hub/CheckoutIT.java)。练习用同一个请求号重放和两个请求号竞争同一买家限额，对照[抢购记录](evidence/v1.1.1/after/)中的订单号与状态分布，写出每组应有的卡片和回执数。

## 17 · 为什么核账成功仍需调查失败

[旧版严格断言](evidence/v1.1.1/logs/baseline.log)因三次助手业务超时失败，而[同库核账](evidence/v1.1.1/logs/basereconcile.log)通过。用户可能在提交后遭遇断流，也可能根本没进应用。订单数无法告诉我们用户是否拿到凭证，失败的找馆请求也不生成订单。

运行 `./demo concurrency --yes`，从 [redeem_recovery.exercise](tests/redeem_recovery.py) 观察提交后故意不读取响应的路径。练习用[三次核销决策](evidence/v1.1.1/gw2/redeem-recovery.json.gz)解释为什么两条核销、两条撤销和一次取消最终恢复原余额，为什么不能给未确认交易换一个请求号。

## 18 · 跨语言时限怎样分配

每层都要知道还剩多少时间。Python 的读取、工具和整轮分别受 2 秒、3 秒、离线 9 秒约束，重试共享工具剩余预算。Java 还有会话检查、校验和清理。上游已经放弃时要关闭流、取消未完成的任务、释放席位并撤销临时授权。调度停顿可能令异常在名义截止点后才被观察到。

查看 [GuideBridge.readResponse](src/main/java/hub/GuideBridge.java) 和 [Python 只读客户端](assistant/runtime/io.py)。运行 `./demo faults --yes`，对照 [guide.jsonl.gz](evidence/v1.1.1/after/guide.jsonl.gz)。练习把 trace 和 id 对齐，找出一次 clock 超时及一次 shops 超时，解释为什么两次外层都可能返回 200。

## 19 · 冷启动和稳定运行怎样分开

区分容器启动、Flyway 迁移、第一次查询、第一笔带工具的问答、预热后的吞吐及重启后的再次冷读。一个成功的 SELECT 1 不经过 MyBatis 业务映射、Redis 输入快照和摘要序列化。预热公开读也不能替代第一次真实问答。

从 [supervisor.start 与 prepare_reads](infra/supervisor.py) 进入，分别查看[原版未就绪](evidence/v1.1.1/logs/baseup.log)与[初版候选启动](evidence/v1.1.1/logs/gw.log)。运行 `./demo eval --yes`。练习记录每个节点的首次读、smoke、动态与全工具两组的首轮结果，比较按题复测与新建环境重跑的证据强度。

## 20 · 如何证明收益可重复

保留输入和失败，写清代码 SHA、数据重建方式、并发、客户端节奏、资源配额与实际调度。先固定实验，再做成组对照。热点试验轮换策略顺序，减少永远由第一组承担冷启动的偏差。若主机争用或探测缺口不同，不能把全部差异归给一处修改。

阅读 [contention.plan](experiments/contention.py) 与 [soak.phase](experiments/soak.py)。用 `python3 evidence/v1.1.1/summarize.py` 复算[归档](evidence/v1.1.1/README.md)。练习为同一个结论分别列出支持证据、反例、样本量和下一次最小对照。保留失败组时仍成立的结论，才适合成为复盘的主张。

## 21 · 客户端等了 30 秒，服务端却在第 46 秒成交

**先讲事实。** [load1 原始分段](evidence/v1.1.1/load1/spans.jsonl.gz) 的 trace 617c1b56 关联第 32 单。客户端超时并不能回滚另一个进程的事务。旧页面把待确认报价放在 sessionStorage，关页会丢失原号。若生成新号重发，数据库会正确地把它当作另一笔交易。

**画一条两行的时间线。** 浏览器写入报价，POST，读超时，原号 GET 暂未命中，重新登录查回。下面一行是服务端核身份、锁买家、查重、锁商品、发卡、同事务事件、审计、提交。将断点放在 [ordinary](src/main/java/hub/CommerceCheckout.java) 的 replay 前和 issue 末尾。再看 [测试驱动](tests/purchase_recovery.py) 的 buyer_locked、uncommittedAtTimeout 和 lateCommit。驱动用真实 InnoDB 锁控制顺序，客户端 250 ms 的读取窗口是故障注入，不用于衡量 30 秒 SLA。

| 备选 | 代价和验证 |
|---|---|
| 增大等待或自动重发 | 无法排除提交后丢包，长等待占用资源。只能对已证明回滚的 1213 牺牲者做有限重试。 |
| 编号与终态同事务 | 首次原号的结果在提交前不可见。买家锁、唯一键和载荷比对防止重放发两张卡。现有 API 的 404 无法证明从未到达。 |
| 单独持久化受理流水 | 有机会支持跨设备查询受理中状态，需要额外事务、恢复任务和悬挂意图治理。本例未实现。 |

执行 [M5 指南](MAC_M5_REPRODUCTION.md) 的定点回归，核对 [关闭标签页测试](web/payment.e2e.mjs) 是否只有一次 POST。追问同一编号但换了金额、关闭本地存储、授权过期、不同请求买同一商品各会怎样。亲手在临时分支增加一条测试，要求查询别人原号与查询不存在原号对外一致。

## 22 · 一个 200 能否证明助手答对了

把 [core9](evidence/v1.1.1/core9/guide.jsonl.gz) 的 f4caff06 与 [入口 HTTP](evidence/v1.1.1/core9/http.jsonl.gz) 对齐。Python find_gyms 已被取消，Java 可能已经发出进度和 200。原先只有子读返回首部时才拿到 Java trace，未收首部的读取不能精准定位。对比整轮加时、每次重试重新计时和共享剩余时限，后者能限制单次失败对其他请求的影响，但不保证操作系统及时调度。

断点选 GuideBridge.prepare、readResponse、finish 与 [ReadAttempt.observe](assistant/runtime/io.py)。在 `assistant/test_read_deadline.py` 看同一问题使用桥接时刻少一次 GET 的等值测试，再读迟到正文测试。两者都是模拟。运行真实栈后，沿 readId → parentTrace → 实例 → 最终业务状态核对。追问为何业务时间可以固定而真实截止点必须移动，如何保证自限头无法升级权限，JDBC 已经发出的 SELECT 何时真正停止。练习添加一个无效末帧场景，同时断言不续授权、不写摘要、下一轮仍能取得许可。

## 23 · 主浏览器挂了，商品和消息为什么还值得测

原程序从已有交易中挑订单。助手超时可能在第一笔购买之前中断，消息页自然看不到两条投影。保留全局夹具会让上一轮旧数据制造假阳性。现在 [browser-lab.mjs](web/browser-lab.mjs) 为每个用例各下一笔真实普通单，按具体订单等 NOTICE 和 REPORT。浏览器主单追踪仍依赖主流程，对应步骤为 blocked 且整轮非零。代价是多两笔交易、独立会话和投影等待。

在 [Checks.step](infra/acceptance.py) 观察状态变化。执行 `python3 -m unittest discover -s tests -p test_supervisor.py`。模拟返回码 17 是刻意的失败输入，测试应确认后续校验完成、当前轮目录无旧 browser.json、总结果仍失败。追问子进程被杀时如何识别 running、没有开始的步骤能否算失败、CI 如何避免拿到旧检查点。自己改一条依赖边并让测试先失败，再解释为什么这条边属于业务前提。

## 24 · 锁观察本身会不会改变锁竞争

core9 的 SELECT DATABASE() 发生在正式竞争之前，旧流程把容器 CLI、命令行客户端和查询都计入 8 秒窗口。清理又可能覆盖首错。可以延长等待、在应用埋睡眠或换成预就绪的观察连接。本轮采用第三种，分离持锁者、观察者和两个 JVM 的访问。真实等待者仍须在原窗口内出现，撤销后必须同时查余额、流水和激活时间。

在 [desk.py](tests/desk.py) 的 observer、hold_card、await_writers 和 [CommerceRedeem.decide](src/main/java/hub/CommerceRedeem.java) 的 lockCard 处分开调试。运行定点命令，先读 13 个检查点，再检查三次 lost 的原节点、恢复节点和 visit。追问同卡两会话的 SELECT 为何能看到旧状态，等待时取消先抢到锁会怎样，以及观察账号的最小授权。练习查证连接断开后事务回滚，别把清理日志当作业务结论。

## 25 · 余额和流水总数都正确，为什么还是撤错了

[这轮原始复核](evidence/v1.1.2/logs/visit-final.log) 中，卡 6 同时有流水 5 和 6。刷新时旧行暂存，脚本取会员与卡匹配的第一行，再等整行出现 #6。卡号已经满足这个条件，旧按钮会撤销流水 5。剩余次数仍为 2，4 笔到店、3 笔有效和 1 笔撤销都正确。仅凭聚合数值无法验证用户意图。

增加 sleep 只能改变窗口。现在 [visitRow](web/browser-lab.mjs) 同时匹配第一列的流水号和会员卡单元格。[真实驱动](web/desk.e2e.mjs) 再核对确认框、原号查回的结果和数据库。多了对表格结构的依赖，修改列时也要维护定位器。断点选 Desk.vue 的 reverse、CommerceRedeem 的 receipt 与测试的 loseResponse。先在 web 下运行 `node --test desk-visit.test.mjs`，再运行独立实例的定点命令。尝试在表格中插入 60 或一张卡号同为 6 的旧行，证明错误行不会被操作。

面试可追问，若两次消费涉及不同门店、评价资格或激活日期，撤错流水后只校正余额还会损坏哪些事实。进一步设计一条按 visit_id、request_id、shop_id 比对的断言，说明为什么这些标识符不能相互替代。

**如何使用这些材料。** 代码、测试和记录由 AI 在独立参考环境完成。以上是复现任务和讨论线索。面试时区分阅读、独立重跑、亲自修改与实际生产经历。只有自己做过的步骤才适合用第一人称陈述。
