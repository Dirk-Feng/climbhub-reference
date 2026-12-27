# ClimbHub V2.2 系统架构与学习导航

默认时钟为北京时间 2026-06-10 10:00，交易和排班按业务时间，登录、读授权和投递租约按真实时间。默认实例 v22，端口基数 19740。Java 是一个模块化单体，两份相同的进程共享存储，Python 单独运行。图中箭头表示调用或数据流。

```mermaid
flowchart LR
    U[岩友 Vue] --> V[Vite preview 19742]
    M[门店与平台 Vue] --> V
    V -->|/api| C[Caddy 19749]
    V --> A[Arena 历史汇总]
    C --> J[Java A 19740 / B 19744]
    J --> S[Security + Auth]
    S --> G[治理与排班]
    S --> D[Discovery]
    S --> O[交易与核销]
    S --> H[GuideBridge]
    G --> DB[(MySQL 19743)]
    D --> DB
    O --> DB
    H --> DB
    D --> R[(Redis 19745)]
    O --> R
    O --> E[EventStore]
    E --> DB
    DB --> K[Outbox 中继]
    K --> B[Kafka 19746]
    B --> E
    H -->|HTTP NDJSON| P[FastAPI 19741]
    P -->|公开 GET 或临时只读授权| C
    P --> L[本地教材与索引]
```

- [demo](demo) 按绝对路径和实例名生成归属标签，渲染地址、数据库与 Compose 项目。只在本机监听。[supervisor](infra/supervisor.py) 负责构建、探活、重启和验收。Vite 构建阶段只将选定历史指标提供给看板，原始评测对话留在磁盘。
- [AccessPolicy](src/main/java/hub/security/AccessPolicy.java) 限制角色和路由，[Auth](src/main/java/hub/Auth.java) 验证会话与资源归属。品牌是展示字段。商家权限、会员、库存与核销范围由经营主体和门店关系决定。同品牌仍可分属不同主体。
- [Explore 与 Discovery](src/main/java/hub/Explore.java) 以可重复读读取门店、排班和有效最低价，先按原始距离再按 id 排序，按有效匹配项多取一条。展示距离四舍五入。列表与单店的 compact 均从 Summary 裁剪。详情才查商品范围。[VenueCache](src/main/java/hub/VenueCache.java) 缓存版本化排班，不能裁决交易。分页跨请求无统一快照，重复或顺序变化、复核失败需报告不确定性。

## 核心关系

```mermaid
erDiagram
    orgs ||--o{ shops : operates
    orgs ||--o{ members : owns
    accounts ||--o{ members : joins
    accounts ||--o{ sessions : authenticates
    sessions o|--o{ guide_threads : owns
    guide_threads ||--o{ guide_grants : issues
    accounts ||--o| guide_preferences : saves
    shops ||--o{ walls : has
    shops ||--o{ events : schedules
    shops ||--o{ schedule_rules : opens
    shops ||--o{ products : sells
    products ||--o{ product_scope : offers
    products ||--o{ campaigns : promotes
    members ||--o{ orders : buys
    orders ||--|| cards : issues
    cards ||--|{ card_scope : freezes
    cards ||--o{ visits : spends
    visits ||--o| reversals : undoes
    visits ||--o| reviews : qualifies
    visits o|--|| redemption_attempts : resolves
    orders ||--o{ sale_events : emits
    sale_events ||--o| event_receipts : applies
```

SQL 以 [迁移文件](src/main/resources/db/migration) 为准。V14.4 的 visits.member_id 是不可见列，核对或备份要显式列出。实际演练见 [BranchMigrationIT](src/test/java/hub/BranchMigrationIT.java) 和 [MigrationIT](src/test/java/hub/MigrationIT.java)。已有 Agent 分支数据库先停写、备份并验证恢复。限离线测试克隆按原分支资源 validate，再列缺口，只接受 14.1、14.2、14.3、14.4，乱序配置的 target 保持在原版本，补完即恢复顺序模式，最后 validate、再迁移零条并对账。演练脚本只接受 Testcontainers 的临时数据库。没有开放日常启动的乱序开关。DDL 中断要从备份恢复并查因。

## 案例一 · 一笔付款如何变成通知与日报

```mermaid
sequenceDiagram
    participant V as Vue
    participant J as Java
    participant D as MySQL
    participant R as 中继
    participant K as Kafka
    participant W as 消费端
    V->>V: 按用户保存报价与 requestId
    V->>J: POST /api/pay
    J->>D: 买家锁、查原单、校验报价版本与库存
    J->>D: 会员 + 订单 + 卡及范围 + 审计 + NOTICE / REPORT
    D-->>J: 同一事务提交
    J-->>V: 首次回执或重放
    opt 结果未知
        V->>J: GET /api/orders/request/{requestId}
    end
    R->>D: claim 领取有版本的租约
    R->>K: 按事件发送
    K->>W: 可重复投递
    W->>D: 回执、通知或日报、完成状态同事务提交
```

在 [paymentRecovery.ts](web/src/market/paymentRecovery.ts) 的 remember 和 recovered、[OrderSubmission](src/main/java/hub/OrderSubmission.java) 的 ordinary、[CommerceCheckout](src/main/java/hub/CommerceCheckout.java) 的 issue、[EventStore](src/main/java/hub/messaging/EventStore.java) 的 enqueue、claim 和 apply 设断点。Spring 通过注入的代理建立事务，普通购票在事务外用信号量限制并发，事件入库要求调用者已经进入事务。代理边界与同类自调用的区别可结合 [SaleEvents](src/main/java/hub/SaleEvents.java) 观察。Kafka 发送成功不代表用户看到通知，需按 event_id 看回执。抢购另走 [CommerceAdmission](src/main/java/hub/CommerceAdmission.java) 的 Lua 准入，最终约束仍在 MySQL。练习用 [关页恢复](web/payment.e2e.mjs) 与 [原号重查](tests/purchase_recovery.py) 对照故障前后订单数。

## 案例二 · 两家店同时用最后一次

```mermaid
sequenceDiagram
    participant A as 甲店 JVM A
    participant D as MySQL
    participant B as 乙店 JVM B
    B->>D: 锁卡、核对主体和冻结范围
    A->>D: 同卡等待行锁
    B->>D: 到店、扣次、首次激活、意图和审计提交
    D-->>A: 读取最新余额，重放或拒绝
    B->>D: 原门店按 visitId 撤销，重新计算有效到店和余额
    D-->>B: 旧核销回执显示已撤销
```

在 [CommerceRedeem](src/main/java/hub/CommerceRedeem.java) 的 decide、reverse 和 [CommerceStore](src/main/java/hub/CommerceStore.java) 的 lockBalance、recompute 跟踪 READ COMMITTED、行锁和唯一键。取消未决意图与撤销已发生的到店是两种操作。交易不改历史报价。评价资格由有效到店决定。练习对照 [双实例恢复](tests/redeem_recovery.py)、[前台 13 步](tests/desk.py) 与 [总账](tests/reconcile.py)，看发卡店 sales 与核销店 validCount 的差别。

## 案例三与四 · 从自然语言到可复核计划

```mermaid
sequenceDiagram
    participant U as Chat.vue
    participant J as GuideBridge
    participant T as GuideAccess / MySQL
    participant P as Python Harness
    participant R as Skills 与 RAG
    participant D as Java 查询
    U->>J: 问题、版本、策略、逐轮授权
    J->>T: 验证登录与线程版本，更新 revision，短期只读凭据
    J->>P: 问题、条件摘要、可用偏好、时钟、时限与 trace
    P->>P: V1 LangGraph 或 V2 Copilot.prepare / loop
    loop 在轮数、工具和时间预算内
        P->>P: 选择工具，验证可见性、参数与是否重复
        P->>R: 技术资料、章节、练习
        P->>D: 每个时段公开查询，授权后另取本人权益
        D-->>P: Java 事实与子请求编号
    end
    P->>P: 约束求解、单馆复核、引用与费用绑定
    P-->>J: progress 与唯一终帧
    J->>T: 按 revision 提交摘要，释放当轮授权
    J-->>U: 结果、证据、可选偏好草稿
```

3. 从 [Chat.vue](web/src/Chat.vue) 和 [流读取](web/src/agent/stream.ts) 跟到 [GuideBridge.invoke](src/main/java/hub/GuideBridge.java)、[V1 图](assistant/runtime/harness.py) 或 [V2 循环](assistant/copilot/runtime.py)。在 [provider.decide](assistant/copilot/provider.py) 比较 full、dynamic 与 discover 可见工具。模型可选动作、顺序和候选，离线策略由程序选择。工具入参、日期、权限和费用必须经程序核对。MCP 只支持 gyms、calendar、knowledge，个人读取始终走受限 Java 接口。练习给云栖馆唯一抱石区换线，核实整馆仍营业与推荐改变。
4. 在 [state.py](assistant/copilot/state.py)、[技能载入](assistant/copilot/skills.py)、[检索](assistant/rag/retrieve.py)、[课程](assistant/copilot/lessons.py) 和 [planner.solve](assistant/copilot/planner.py) 设断点。显式条件覆盖长期偏好，偏好草稿经用户确认才写表。教材可用中文 BM25、改写、可选 BGE 和精排。动态价格和排班只从接口取。卡片别名仅在当轮稳定，按跨店共享余次和首次激活时间模拟每场，局部改期后仍要重查。练习按 [真实联动](tests/linkage.py) 将五次卡用到剩两次，查看三场新增费用，再撤销最后一次，核实结果与票夹。

## 案例五与六 · 隔离和定位失败

5. [桥接层](src/main/java/hub/GuideBridge.java) 每个 JVM 最多 6 轮，[FastAPI](assistant/runtime/api.py) 12 轮、24 个 HTTP 连接。Java 不跨模型调用持有数据库事务。桥接上限 30 秒，预留清理时间。[子读](assistant/runtime/io.py) 默认单读 2 秒，V1 工具 3 秒，V2 工具 8 秒，预算取较严者。个人读取不因预读超时再发。Python 异常时取消同组任务，Java 检查终帧和 EOF。显式退化帧只允许白名单意图进入 [recover](src/main/java/hub/GuideAccess.java)，不保存推测或新授权。彻底断链无法回传新意图。练习运行 `./demo recovery --yes`，查看两个实例之间 408 后的停车追问。并发上限降低挤占风险，共用 Servlet 和数据库仍须监测。
6. 在 [Diagnostics](src/main/java/hub/Diagnostics.java)、[观测脚本](evidence/verification/observe.py) 跟踪入口 X-Request-Id、Python trace.id、Java 子请求 parentTrace、readId 和新 traceId。支付侧追 sale_events.trace_id、审计和 event_receipts，查投递积压与死信。平台有权限读指标，计数按节点区分。练习从 [联动记录](evidence/v2.2/linkage/correlation.jsonl) 任选一个入口，核对工具数量、节点与响应耗时，留意 HTTP 200 内的业务 timeout。

## 延伸阅读

建议先按上述六例亲手调试，再读 [数据库与索引](DATABASE_OPTIMIZATION.md)、[缓存与锁](REDIS_DESIGN.md)、[Kafka](KAFKA_RELIABILITY.md)、[有界线程与虚拟线程实验](src/main/java/hub/messaging/BoardWorkers.java)。继续读 [Agent 架构](AGENT_V2_ARCHITECTURE.md)、[检索](RAG_DESIGN.md)、[V2.1 评测](V21_EVALUATION.md)。最后分别用 [Java 面试练习](BACKEND_INTERVIEW_GUIDE.md)、[Agent 面试练习](V21_INTERVIEW.md) 和 [整栈案例](INTERVIEW_GUIDE.md) 复述证据、限制及替代方案。历史报告的端口、基线和结果以各自版本为准。
