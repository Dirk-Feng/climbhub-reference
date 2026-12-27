# ClimbHub Reference V1.1 交付导航

任务分支 [codex/backend-v1.1](https://github.com/Dirk-Feng/climbhub-reference/tree/codex/backend-v1.1) 从 [v1.0.0](https://github.com/Dirk-Feng/climbhub-reference/tree/v1.0.0) 的 757559f 独立开发。[PR #3](https://github.com/Dirk-Feng/climbhub-reference/pull/3) 目标为 main，交付时保持未合并。沿用 Maven 制品名称 reference-1.0.0.jar 以保持启动方式，运行版本应看提交号。

| 从哪里开始 | 可以回答的问题 |
|---|---|
| [README](README.md) · [验收版本和原始证据](V1_1_ACCEPTANCE.md) | 如何在 Linux 或 Mac 选择实例、构建、回归、判定哪些结论实际成立 |
| [架构与分布式设计](BACKEND_ARCHITECTURE.md) | 两个 JVM 如何协调，哪些模块一起提交，哪些是独立只读请求 |
| [API](CONTRACT.md) · [核销状态与会员接口](COMMERCE.md) | 旧客户端能否重放，怎样找到真实流水，取消后还能否扣减 |
| [数据库与升级](DATABASE_OPTIMIZATION.md) · [Redis](REDIS_DESIGN.md) | 用版本写保护排班，用版本读隔离缓存，如何确认 SQL 代价 |
| [Kafka 与日报](KAFKA_RELIABILITY.md) · [观察一次请求](OBSERVABILITY.md) | 如何区分发送、入账与确认，如何修复损坏的日报 |
| [容量报告](CAPACITY_REPORT.md) · [十个专题和技术栈](BACKEND_INTERVIEW_GUIDE.md) | 实验改变了什么，收益与代价如何比较，哪些仍应亲手复现 |

## 交付结论

**适合作为长期 Java 后端工程参考，尤其适合学习数据一致性、冲突恢复和证据复核。** 门店、权益与交易仍在同一模块化单体内，跨 JVM 共享 MySQL 事实，依赖外部服务的投影和搜索可以独立失败。工程同时保留旧行为复现、修复、反例、计划和浏览器证据。用于真实商业系统前，仍需补充容量基线、高可用基础设施、支付对账、隐私治理和运维保障。

验收以 [8b05f7175a2065953b12b6007544f8801c406068](https://github.com/Dirk-Feng/climbhub-reference/commit/8b05f7175a2065953b12b6007544f8801c406068) 为最终运行时检查点。此后只改说明、实验结果和离线汇总。初次 267463d 整套通过。新克隆 8b05f71 的单命令验收因助手超时中断，分段复测又遇到滚动启动连接超时。保留失败并在原数据上完成后续全部检查。完整过程见[验收](V1_1_ACCEPTANCE.md)。3aa7867 的性能结果与最终修订的重测单列，避免跨版本混用。

| 状态 | 工程事实与证据 |
|---|---|
| 已实现 | 局部实例隔离，V14.1–14.4 增量，核销查询与取消，会员摘要和独立分页，找馆摘要，城市规范化，排班及商品版本，投递租约，消息搜索、订单联查和日报修复。对应操作见下方五条路线。分布式设计合并至架构文档 |
| 真实本地验证 | Java 24 个单测和 20 个 MySQL 集成测试，Python 46 个单测，Playwright 三端、跨 JVM 同号竞争、真实 Redis 和 Kafka 故障及恢复、13 张表停机重启核账。两种助手策略同轮 116/116，另有两次失败记录 |
| 模拟或替身 | 模拟支付成功和故障，离线模型决策，特意截断、延迟的 HTTP 流，浏览器丢包和存储配额。助手读业务数据走实际本地 HTTP。压测数据均为虚构，数据库与中间件真实运行 |
| 已写未单独运行 | Jenkins 和 GitHub Actions 配置未在远端执行，Mac 启动说明未实机验收。concurrency、eval、reset 的共用步骤已由整栈命令调用，未把每个别名单独重建一遍。独立 mvn verify 的发现规则由 package 和 Failsafe 两阶段覆盖 |
| 未实现或未部署 | 未引入支付网关、远程模型、跨机服务拆分、集中式追踪与告警后端。当前单机 4 核已出现超时，未搭建多 Broker 实验拓扑，无法据此判断副本切换和跨机容灾。无生产流量和远程部署 |
| 仍有边界 | 单机健康检查和助手两秒查询预算会遇到间歇超时，数据库连接失败可能需要重新启动节点。前台编号保存在当前标签页，清空后需查流水。同一卡上不同操作员刻意复用同一个随机编号会被唯一约束拒绝，无法读取他人的记录，需要人工核查。长尾、跨页快照、名称搜索和稀疏撤销详见容量报告 |

**持续负载未通过全成功断言。** [混合负载](CAPACITY_REPORT.md#15-分钟混合负载)完成四个阶段，实测 918 秒、11,919 次请求，11,892 次业务有效。网关 21 次无可用上游，另有 6 次助手超时。598 笔模拟购买全部发卡，1,196 条消息均有回执，故障与负载后的交易核对均通过。下一轮应在同等资源下先对照健康探针的失败阈值与真实故障切换时间，再考虑放大流量。

### 可以复核的收益和代价

- V1 拒绝丢包后查不到结果，重试仍拒绝。现在拒绝可以查回，主动取消后即使另店撤销恢复余额，同号也不能扣次。取消与扣减争同一卡，先提交的决定生效。平台消息从只筛前 100 条改为数据库过滤，旧目标前有 111 条新消息仍能定位。
- 10,000 次到店的单会员查询 2,097,336 B → 72 B，6 → 3 个 SELECT。后一版只返回匹配摘要。25 店商品范围夹具的找馆列表 343,364 B → 6,612 B。排班冲突由两次 200 变为 200/409。
- 10 万笔订单的深分页，OFFSET 与已知游标读取 20 行，Handler_read 分别为 20,081 和 20。改写跨店 JOIN、增加消息筛选索引未得到稳定加速。单并发看板串行 P99 更低，六并发虚拟线程 P95 更低，默认仍为有界线程池。
- **优先解决热点库存事务和数据库连接竞争。** 首次 100 人直抢时会话读取也在等连接，共出现 45 个 500。在鉴权前增加并发保护后，故障恢复后的 30 人直抢预热又出现 6 次 503，同一窗口记录 6 次锁等待超时。后续 1,800 次请求没有超卖，吞吐低于旧样本。下一步按活动做有界排队、分离日常读写和抢购预算，测量持锁时间与提交时间，再决定是否拆分热点。单纯扩大线程或连接池会让更多请求争用同一行。

### 在 Apple Silicon 上复现

先开启 Docker Desktop 并确认本机 Docker socket 可用。按 [README](README.md#从零启动) 配好原生 JDK 21、Maven 3.9、Node 22.12+、Python 3.11/3.12、curl。进入本分支后用独立标识和空闲端口。下列命令中 test 会清空并重建本实例演示卷，请勿用于需保留的数据。

```bash
export CLIMB_INSTANCE=mac11 CLIMB_PORT_BASE=20740
./demo doctor
(cd web && npm ci && npx playwright install chromium)
./demo up
./demo status
# http://127.0.0.1:20742/  /merchant/  /platform/
CAPTURE=1 ./demo test --yes
./demo down
```

### 最值得单步调试的五条路径

1. [CommerceRedeem.decide](src/main/java/hub/CommerceRedeem.java) 与 tests/desk.py。观察 404 后等待锁的原请求和取消请求谁先提交。
2. [CommerceCheckout](src/main/java/hub/CommerceCheckout.java) 与 CheckoutIT、tests/market.py。跟踪冻结报价、扣库存、发权益到最后一条范围写入失败的回滚。
3. [CommerceStore](src/main/java/hub/CommerceStore.java) 与 tests/member_capacity.py。把 SQL 条数、查询计划的 loops、MySQL 检查行和实际 HTTP 字节对应起来。
4. [VenueCache](src/main/java/hub/VenueCache.java) 与 experiments/hotspot.py、coherence.py。让旧版本缓存迟到，再检查提交后的营业事实和竞争回源次数。
5. [EventStore](src/main/java/hub/messaging/EventStore.java) 与 MessagingIT、experiments/faults.py。分别追踪旧领取、提交后未确认、重放和重建，检验状态与金额两种不变量。

## 业务验收路线

1. 用岩友端 user2 登录，确认票卡权益。另一标签用 owner1 在销售店修改相同价格的次数或范围。旧页面购买应要求重新确认。新请求必须带 revision，过时版本返回 409。成功单的同号重放仍按原商品、活动、金额和不可变权益返回，不能用同号购买另一件商品。
2. 商家进入前台，搜索可同时匹配会员号和卡号的编号，先确认身份再点开卡券、到店和撤销。查看权取决于主体，核销权还取决于当前门店是否在那张卡的历史范围内。核销响应丢失时可查原请求、重试或主动结束。取消与核销争同一张卡，已经成功则显示真实流水，需要纠错时另走撤销。双端竞争和断网重现由 tests/desk.py 与 web/desk.e2e.mjs 执行。
3. owner1 与 shop1 同时打开同一天排班。先添加午休，再由另一页延长营业。第二页收到冲突后保留草稿，重新读取再核对。对特殊日期、墙区、换线和闭馆使用同一门店版本。删除也必须带 expectedVersion。城市搜索同时接受带市和不带市的常见写法，未接入全国行政区划字典。
4. 平台进入消息与运行监控，从状态统计下钻，按事件类型、业务日和订单筛选，按订单核对卡、通知和日报。重放仅针对 DEAD。按店按日先核对再重建，新增交易不需要全站停写。恢复依赖订单、消息与回执完整。
5. 找馆列表返回紧凑数组，头部 X-Has-More 给出可继续翻页的提示。完整商品和范围留在详情。Python 用 25+1 判断候选截断，支持前一日延续加当日最多 16 段时间。保留 Java 业务权限复核和 Python 的 256 KiB 接收上限。

## 与 V2.1 合流的清单

仅依据任务说明中的 V15、V16 和本分支相对 757559f 的实际改动制定。本轮没有检查或改写 Agent 分支、PR #2 或它的数据，以下均须在后续集成分支复核。

- 先按 [迁移和合流操作顺序](DATABASE_OPTIMIZATION.md#迁移和合流操作顺序) 处理 V14、V14.4、V15、V16 四类数据库。保留历史脚本与 checksum。对应用顺序高于 14.4 的库需要显式演练，避免低版本被跳过。
- Python 仅改 `assistant/runtime/tools.py` 并新增 `assistant/test_venue_contract.py`。保留新分支的偏好、记忆和 scope 语义，同时重验城市标准化、摘要字段、日历 17 段、截断标志和候选排序。客户端如依赖列表中的 products、intro、notice，应改用详情。按需读价格和适用范围，不把完整商品目录放回候选。
- 逐字段比对 GuideBridge 的请求记录、事件行、进度、trace、answer 与 memory，核对 GuideAccess、AccessPolicy、白名单及撤权后的在途请求。新工具如需要更多数据应先设计有界 DTO，再加入 scope。检查 API 路径、NDJSON 事件上限、超时及授权释放。保持原有两种策略的冻结评分，并分别追加新能力测试。
- 逐项合并 demo、infra/supervisor.py、Compose、application.properties、前端找馆和经营台、CONTRACT、README、Jenkinsfile 与工作流。新端口和测试脚本必须纳入实例渲染，逐一确认命名空间、Kafka 原主题积压及消费者组。保留两类独立证据目录，重新跑三端、隐私、交易、故障和授权回归。
- 合流时不混跑新旧写入程序。旧核销不会写 attempts 或 member_id，旧排班和商品编辑也无法携带预期版本。升级前排空旧请求并停写，协调更新 Java、Python 和 Web。升级失败应按演练过的备份恢复，不能只切回旧 jar。

维护记录见 [V1_1_PROGRESS](V1_1_PROGRESS.md)。V1 的 PERFORMANCE、ACCEPTANCE、ROUND3_DELIVERY 以及原 evidence 中的历史数字均保留各自适用版本。
