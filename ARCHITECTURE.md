# 从一次找馆到一张跨店卡

> [V2 增量架构](AGENT_V2_ARCHITECTURE.md) 沿用下述部署拓扑。Flyway V15 新增长期偏好，V16 隔离协议版本。向量库和可选权重只放本机 .run，MCP 通过 stdio 显式启动。

## 部署与边界

```mermaid
flowchart LR
    U[岩友手机视图] --> V[Vue 3 / Vite 18742]
    M[商家桌面] --> V
    P[平台桌面] --> V
    V -->|/api| C[Caddy 18749]
    C --> A[Java A 18740]
    C --> B[Java B 18744]
    A & B -->|短期只读能力 + NDJSON| F[FastAPI / LangGraph 18741]
    F -->|白名单 HTTP GET| C
    F -.显式启用.-> L[外部模型适配器]
    subgraph Docker Compose
      D[(MySQL 8.4 18743)]
      R[(Redis 7.4 18745)]
      K[Kafka KRaft 18746]
    end
    A & B -->|Hikari / MyBatis / JdbcClient| D
    A & B -->|缓存 / Redisson / Lua| R
    A & B <-->|两组消费者| K
```

`demo` 在本机运行有状态进程的监督脚本，固定项目名和 loopback 端口。两个 JVM 使用同一 jar 和同一数据库。Caddy 轮询、主动探活并立即刷新流式响应。浏览器拿到写入超时不能依据超时判断交易结果，用原编号查单。Python 没有数据库连接，Java API 同时服务三端和受控工具。没有跨服务事务协调器。

## 代码定位

| 边界 | HTTP 接入 → 应用逻辑 | 数据或领域对象 |
|---|---|---|
| 认证 | security/AccessPolicy → IdentityController → Identity | SessionDirectory、LoginBudget、Auth、Actor |
| 组织、人员、审计 | GovernanceController → Governance | orgs、accounts、shops、staff、audit |
| 排班与公开查询 | OperationsController → Operations，Explore → Discovery | Schedule、Venues、VenueCache |
| 商城与交易 | CommerceApi → CommerceManagement、CommerceAdmission、CommerceCheckout | CommerceCatalog、CommerceStore、Commerce、SaleEvents |
| 会员、到店、评价 | CommerceApi → CommerceRedeem，CommerceReviewApi → CommerceReviews | Balance、CommerceFeedback、CommerceReports |
| 通知与经营投影 | messaging/EventConsole → Projections，KafkaDelivery → EventStore | sale_events、event_receipts、notices、daily_sales |
| 助手 | GuideBridge → GuideAccess → Commerce.eligible | guide_threads、guide_grants、assistant/runtime |

路径相对 `src/main/java/hub`。安全、消息独立子包，其他模块保留包可见性，按服务和 mapper 划界，尚无编译期依赖检查。主要业务用 record，短回执及少数旧入口沿用 Map。默认事务隔离 READ COMMITTED，找馆和权益复核等同轮多语句查询单独用 REPEATABLE READ。数据库时间用于登录和消息调度，Timebox 用于业务时间。

## 数据关系

```mermaid
erDiagram
    ORGS ||--o{ SHOPS : operates
    ORGS ||--o{ STAFF : employs
    ORGS ||--o{ MEMBERS : owns
    ACCOUNTS ||--o{ MEMBERS : joins
    ACCOUNTS ||--o{ SESSIONS : signs_in
    SESSIONS o|--o{ GUIDE_THREADS : binds
    GUIDE_THREADS ||--o{ GUIDE_GRANTS : issues
    SHOPS ||--o{ WALLS : has
    SHOPS ||--o{ SCHEDULE_RULES : follows
    SHOPS ||--o{ EVENTS : overrides
    SHOPS ||--o{ PRODUCTS : sells
    PRODUCTS ||--o{ PRODUCT_SCOPE : permits
    PRODUCTS ||--o{ CAMPAIGNS : promotes
    CAMPAIGNS o|--o{ ORDERS : prices
    MEMBERS ||--o{ ORDERS : pays
    ORDERS ||--|| CARDS : issues
    CARDS ||--|{ CARD_SCOPE : snapshots
    CARDS ||--o{ VISITS : uses
    VISITS ||--o| REVERSALS : cancels
    VISITS ||--o| REVIEWS : enables
    ORDERS ||--o{ SALE_EVENTS : emits
    SALE_EVENTS ||--o| EVENT_RECEIPTS : applied
    ORDERS ||--o| NOTICES : informs
    SHOPS ||--o{ DAILY_SALES : aggregates
```

品牌是门店展示字段，同名品牌不共享会员。主体与消费者唯一确定会员，门店销售订单，核销店来自 visits。普通商品与活动各维护自己的总配额和已售数。V4 演示订单及老库支付早于 Outbox，V10 初始化日汇总，历史不补发站内信。V1–6 的 DDL 与种子保留，V7–12 分别增加读路径、商城、助手授权、消息、配额上界和无效信封记录。V13 新增失败优先排序索引，V14 为新事件记录真实入表时间。

## 1. 登录、换任与权限复查

```mermaid
sequenceDiagram
    actor User as 浏览器
    participant A as 实例 A
    participant DB as MySQL
    participant B as 实例 B
    User->>A: POST /login
    A->>DB: 独立提交用户名尝试次数
    A->>DB: 检查主体、启用、BCrypt 或本地模拟身份
    A->>DB: 存随机令牌摘要、8 小时过期和审计
    A-->>User: 明文令牌一次
    User->>B: Authorization Bearer
    B->>DB: 查摘要、有效期、角色、主体和门店
    B->>B: Spring Security 路由 + Auth.shop
    B->>DB: 写事务中复查会话并持共享锁
    A->>DB: 退出、改密、停用或换任后删除相应会话
    User->>B: 重用旧凭证
    B-->>User: 401
```

临时身份只能查询本人、改密或退出。重置他人密码先复验操作者，平台只能重置负责人，负责人只能重置本主体已任命店长的账号。恢复主体后须逐级重发。Redis 不存身份和授权。业务异常返回请求标识，过滤器记录路由模板而非令牌或正文。

## 2. 公开找馆与缓存

```mermaid
flowchart TD
    Q[条件 / 日期 / 位置] --> S[MySQL 当前公开状态、主体和坐标距离]
    S -->|合格 ID 与 schedule_version| R[Redis MGET]
    R -->|命中| P[周模板、特殊日期、墙区与排期]
    R -->|单条缺失| H{本机已有同版本查询}
    H -->|有| J[限时等候同一个 Future]
    J -->|成功| P
    J -->|超过 200 ms 或失败| B
    H -->|无| L[Redisson 限时锁与二次读取]
    R -->|多条缺失或故障| B[三条 IN 批量 SQL]
    L -->|仍缺失| B
    L -->|已填充| P
    B --> P
    P --> D[Schedule 按本次时间重算]
    S --> O[数据库当前在售商品与范围]
    O & D --> T[时间及运动条件匹配后分页]
    W[商户修改] -->|与写入同一事务| V[版本递增，旧键自然过期]
```

缓存键 `chref:demo:plan:v1:<shop>:<version>`，TTL 150–240 秒。无效或未公开 ID 不会创建缓存对象和锁。填充锁后缀 `:fill`，等待 150 ms，租约 3 s，超时回源，失败短暂旁路。并发旧读者可以返回事务开始时的一致快照，只会填旧键。新请求从新版本读取，停用或下架先被 SQL 排除。Redis 无法决定票价、资格和营业结论。含时段筛选按 100 家分批扫描，深页需要更多计算。位置图不请求第三方地图。

## 3. 普通购卡与限时限量

```mermaid
sequenceDiagram
    participant UI as 岩友
    participant J as CommerceApi
    participant R as Redis / 本机信号量
    participant TX as CommerceCheckout
    participant DB as MySQL
    UI->>J: 确认模拟支付 + requestId + 报价版本
    alt 普通票
        J->>TX: ordinary
    else 活动
        J->>R: Lua 计数和准入
        R-->>J: 超限标识 / 故障时走数据库
        J->>TX: campaign
    end
    TX->>DB: 锁消费者、按消费者和请求编号查重
    alt 已有相同事实
        TX-->>UI: replay + 原卡
    else 新支付
        TX->>DB: 核主体、销售店、商品和报价
        TX->>DB: 普通配额或活动行锁、时窗、限购槽位、条件更新
        TX->>DB: 会员、已支付订单、卡、范围快照、两条事件
        DB-->>TX: 同一提交或整体回滚
        TX-->>UI: 已到账
    end
```

活动快拒可先读取售罄状态，幂等键重放仍由数据库判断。Redis 的计数窗口一秒，限制请求速率。每个 JVM 四个抢购许可，默认总入口限制见 CommerceAdmission。不存在 Redis 已占而 MySQL 没单的库存。前端保留请求号，断线重载后按本人请求号查询。没有待支付、真实资金扣款、退款或发货状态。

## 4. 跨店核销与撤销

```mermaid
flowchart LR
    A[甲店] --> C[按主体锁同一 cards 行]
    B[乙店] --> C
    C --> S[校验 card_scope、幂等号和有效期]
    S -->|重复| D[原回执]
    S -->|有效| F[写 visits、首次激活、扣次、审计]
    F --> E[一次有效到店可评价一次]
    F --> R[原店追加 reversals]
    R --> U[重算首次有效到店和余次]
    U --> I[关联评价失效，保留历史]
```

同一标签页把尚未确认的请求号及业务编号写入 sessionStorage，按主体、员工隔离。没有姓名、令牌和可当作余额的缓存值。重新打开先 GET，查到记录即展示原流水，查不到时允许显式以同一载荷再 POST。两次 POST 分别位于两个实例时，卡行锁与唯一键仍然生效。确认完成才允许同卡新操作。关掉标签页、手工清理存储或换设备会失去客户端待核对清单，需人工核查原店到店记录。

时间卡余次为空。到期后纠错同样按剩余有效流水重算，不延长原激活截止日。撤销不改已支付订单及销售金额。丙可查同主体会员，卡范围不含丙时不可扣次。丁查不到该主体卡。

## 5. 订单异步副作用与恢复

```mermaid
stateDiagram-v2
    [*] --> PENDING: 订单同事务
    PENDING --> PENDING: 租约到期或发送失败重试
    PENDING --> SENT: broker 确认
    SENT --> SENT: 缺少回执到期再投
    PENDING --> DONE: 消费早于发送状态更新
    SENT --> DONE: 投影与回执同一事务
    SENT --> DEAD: 消费重试耗尽
    PENDING --> DEAD: 消费重试耗尽
    DEAD --> PENDING: 平台审计重放
    DONE --> DONE: 重投命中回执
```

- 两个调度器每 150 ms 用 SKIP LOCKED 领取最多 32 行，12 秒租约。事务结束后调用 Kafka，生产者开启幂等，acks=all。发送失败按尝试次数退避，上限 30 秒，发送成功 90 秒仍无回执则重投。
- `climbhub-reference.notice.v1` 按消费者分区，组 `climbhub-reference.inbox.v1`。 `climbhub-reference.report.v1` 按销售店分区，组 `climbhub-reference.analytics.v1`。各 4 分区，单节点副本 1。只传事件编号。分区顺序不保证跨调度器的提交顺序，累计和与唯一通知不依赖此顺序。
- 消费端锁事件行，插入唯一 receipt 并更新通知或日报，同事务标记 DONE，返回后按记录提交 offset。失败间隔 350 ms 重试两次，失败行进入 DEAD。无法关联业务的错误信封只存 topic、partition、offset 和错误类别。重复、重放或发送回调不能覆盖已完成结果。
- 入表记录两个时间。`created_at` 是订单业务时间，固定演示钟下不会推进。`enqueued_at` 和 `event_receipts.received_at` 均由 MySQL 取真实 UTC，差值包含等待领取、重试与传输，到回执 SQL 为止。历史缺失显示为空。应用在 afterCommit 增加消费成功计数，宕机仍可能漏掉内存计数，最终依据为持久化回执。
- 平台展示业务积压与失败明细。业务积压、broker lag 和 HTTP 失败是不同指标。单节点无容灾副本，依靠 MySQL 重驱和幂等，未验证磁盘损毁或多机网络分区。

## 6. 对话与授权

```mermaid
sequenceDiagram
    participant U as 岩友
    participant J as GuideBridge A
    participant DB as MySQL
    participant F as FastAPI / LangGraph
    participant M as 离线模拟器或模型
    participant B as Java B 或 A
    U->>J: 需求、对话 ID、逐轮授权
    J->>DB: 绑定当前会话、轮次版本、摘要、可选 35 秒短授权
    J->>F: 问题 + 摘要 + 可选临时令牌
    loop 限轮次与调用预算
        F->>M: 脱敏需求和当前允许的工具
        M-->>F: 结构化规划或原生工具调用
        F->>B: 白名单 GET，只有本人权益附短授权
        B->>DB: 会话、主体、权益与实时事实
        B-->>F: 结构化事实
        F-->>J: 进度
    end
    F->>F: 硬条件、矛盾与候选复查
    F-->>J: 答案、证据、轨迹、最小摘要
    J->>DB: 版本匹配才提交，释放短授权
    J-->>U: NDJSON 最终帧
```

短期摘要分别保存 plan、opted_in 与 revoked。取消勾选在下一轮开始时由 Java 撤销旧许可，中文撤权由 Python 解析并随版本提交。已撤权时旧客户端只发 consent=true 不会重新签发。重新勾选使 renewConsent 生效，仍需本轮 consent、有效登录与只读工具校验。20 分钟空闲过期。切换身份必须新建会话，后发轮次会撤销旧授权，旧轮结果不能写回。前端展示决策行动和依据，不收集私有推理过程。详见 [Agent 设计](AGENT_DESIGN.md)。
