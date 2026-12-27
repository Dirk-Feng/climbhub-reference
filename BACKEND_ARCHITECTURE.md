# V1.1 后端架构与分布式取舍

## 从浏览器到数据

图中端口为默认实例 v11。换实例时以 `./demo status` 为准。所有入口只在本机开放，三个 Vue 入口共用一套 API。数据库记录采用固定业务时钟或中国时区，租约、回执、会话过期均使用数据库 UTC 时钟，不能拿固定演示日期计算投递延迟。

```mermaid
flowchart LR
    U[岩友 / 商家 / 平台] --> V[Vue 19742]
    V --> G[Caddy 19749]
    G --> A[Java A 19740]
    G --> B[Java B 19744]
    A & B --> D[(MySQL 19743)]
    A & B --> R[(Redis 19745)]
    A & B <--> K[Kafka 19746]
    A & B --> P[Python FastAPI 19741]
    P -->|限只读路径| G
```

部署两个 JVM 可以滚动维护、分摊请求并暴露进程内锁的局限。单机断电、数据库不可用、网关失效仍会中断服务。Caddy 轮询，主动探针访问 /api/live 检查进程响应。启动器与状态命令仍用 /api/health 检查 SQL。每个 Java 进程就绪前读取一次公开列表，启动流程另检查带时间窗的候选与单馆摘要。探针阈值和代价见[网关对照](GATEWAY_EXPERIMENT.md)。HTTP 的 X-Instance 和回执 instance 可核实处理节点。会话和只读授权可跨 JVM 撤销，浏览器在本标签页保存未决购买编号，前台保存独立核销意图。网关不能替代应用的请求去重。

## Java 依赖与事务

```mermaid
flowchart TD
    F[security.AccessPolicy] --> S[SessionDirectory]
    A[Auth 请求范围] --> S
    C[CommerceApi] --> O[OrderSubmission / CommerceAdmission]
    O --> T[CommerceCheckout]
    T --> X[SaleEvents]
    X --> E[messaging.EventStore]
    C --> U[CommerceRedeem / CommerceReviews]
    M[CommerceMembersApi] --> Q[CommerceMembers]
    Q & T & U --> L[CommerceStore / CommerceCatalog]
    J[Explore / Discovery] --> H[VenueCache]
    J & H --> V[Venues / Schedule]
    G[Governance / Operations] --> A
    Y[GuideBridge] --> Z[GuideAccess]
    Z --> A
    N[EventConsole] --> B[EventBoard / BoardWorkers]
    N --> W[Projections / ReportRecovery]
    E & L & V & W --> D[(同一 DataSource)]
```

按变化原因拆分应用服务，保留根包内包可见的交易模型和 Mapper。消息看板查询、线程管理、日报修复各有独立入口，身份校验在同步请求线程完成。依赖图展示主要调用，未列出每条鉴权、审计或只读关联。尚无 ArchUnit 强制边界，老接口仍有只返回 id 或 ok 的 Map。评审时优先检查是否把事务注解放在代理可拦截的外部方法，是否向后台线程传递了请求作用域对象。

- 身份由 BearerFilter 初查，写操作 Auth.session 在事务内再查。撤权先删除会话或停用经营主体，后续请求不得借缓存继续写。核销必须同时满足店铺权限、会员所属主体和发卡时的 card_scope。
- 普通购买用 OrderSubmission 调用事务代理。仅当 MySQL 1213 与 SQLState 40001 同时成立才用相同入参再执行一次。锁等待超时、提交结果未知和普通业务拒绝各有不同含义。连接级行锁等待预算为 8 秒，另有 3 秒连接池获取预算。满额时保留请求号查询。没有对外部调用做通用重试。
- READ COMMITTED 写事务先锁消费者再读原单，同号结果优先于新报价检查。普通销售锁商品，活动销售另锁活动，核对两份版本、库存和限购槽位；每次写都重新判断权限。Redis 入口限速只减压。库存更新行数、每用户限购唯一键、会话与订单唯一索引才决定事实。
- 会员、找馆及精确订单联查采用 REPEATABLE READ 同一快照。会员查询在数据库按主体限界，按卡号查出所有者再与会员编号合并，命中两人由人工确认。统计看板两项独立读允许时点不同，超时可只给列表并标记 partial。精确订单定位不走并行快照。

```mermaid
sequenceDiagram
    participant U as 浏览器
    participant S as OrderSubmission
    participant T as CommerceCheckout 事务代理
    participant D as MySQL
    participant R as KafkaDelivery
    U->>S: 请求号、商品、版本、确认价格
    S->>T: ordinary
    T->>D: 锁买方，查询原成交
    alt 已支付且参数一致
        D-->>T: 原始订单和已发卡
    else 新请求
        T->>D: 锁商品，检查版本并条件扣库存
        T->>D: 会员、订单、卡及范围快照
        T->>D: NOTICE、REPORT、审计
    end
    T->>D: 提交，异常整笔回滚
    T-->>S: 成交或同号重放
    S-->>U: 流水
    R->>D: 只领取已提交事件
```

核销以卡行为所有门店的串行点。相同操作者与请求编号、相同卡与请求编号都有唯一约束，防止不同卡并发时绕过行锁。拒绝需要提交尝试记录，Controller 在代理返回之后再映射 409。若先抛异常，数据库会回滚拒绝凭据。见 [核销状态机](COMMERCE.md) 和 [消息及恢复](KAFKA_RELIABILITY.md)。

## JVM 资源预算

每实例 Hikari 16 个连接，Tomcat 最多 120 线程。BoardWorkers 准入 8 个请求，基础数据在请求线程读取。pool 使用 4 个工作线程和 4 个队列位置，virtual 每任务创建虚拟线程并用 4 个许可限制聚合读，serial 直接调用。两种并发方式都由父请求掌握 2.2 秒预算，SQL 提示最多 1.8 秒。只显式传递 traceId，结束清理 MDC，不传播 ThreadLocal 事务或登录对象。父请求放弃等待未必能停止 JDBC，底层预算仍然必要。serial 两条 SQL 各有预算，不能把 2.2 秒当作全路径硬期限。这里借用了结构化并发的生命周期思想，未启用预览 API。

## Java 与 Python

```mermaid
sequenceDiagram
    participant J as GuideBridge
    participant D as GuideAccess / MySQL
    participant P as FastAPI
    participant C as Caddy
    participant B as Java 任一节点
    J->>D: begin 绑定会话与本轮授权
    D-->>J: 短事务提交
    J->>P: 复用 HttpClient POST，携带本轮 traceId
    P-->>J: NDJSON 进度
    P->>C: GET 白名单路径，附父请求号
    C->>B: 可跨实例
    B->>D: 当轮授权与会话复查
    B-->>P: 摘要或日历，独立子请求号
    P-->>J: 结果与摘要
    J->>D: complete 校验会话、版本和撤销
    J->>D: finally 释放临时授权
```

每 JVM 同时最多六个助手请求，超限在创建授权前返回 503。连接预算 2 秒，默认整轮 30 秒，读到响应头后仍定时关闭输入流。每行先限制 65536 个字符，再反序列化，最多 48 行。Java 对带授权的 POST 不做应用层重试。Python 在进程生命周期复用 httpx，最多 24 连接、12 个流式任务，读取 Java 的单次预算 2 秒，最多 256 KiB，只对部分暂时性只读错误重试一次。断流后撤销本轮能力，客户端仍可直接使用找馆和交易接口。没有引入额外的熔断状态机。

## 以后如何拆

优先独立演进只读搜索、站内通知、日报或离线分析。先保证有可追溯的事件与可重建的读模型，再考虑复制数据。交易与权益若拆库，会出现扣库存后发卡失败、超时重试重复发卡、取消时权益已经核销等新状态。当前本地事务适合同一数据库内的硬约束。Outbox 只解决提交后可靠传播。可补偿的长流程适合 Saga，需要补偿幂等和人工悬挂处理。必须先预留名额的跨服务流程才考虑 TCC，需处理 Try 超时、空回滚、迟到确认和预留过期。以上拆分方案均未部署。

抢购入口在 Spring Security 的 `BearerFilter` 中先限制每进程同时执行的请求数，再做会话读取。之前只在 `CommerceAdmission` 内限制保护组，无法阻止会话查询、活动策略查询先耗尽池。直抢对照仍跳过 Lua 和四个事务前许可，三个实验组共用十个外层许可。PAIRED 仅限本地实验，额外限制同一活动的准入，详见[热点交易](HOTSPOT_ENGINEERING.md)。入口等待不持有数据库连接，仍占用 Servlet 线程。当前没有为健康检查预留独立连接池。压力下的实测与局限见[容量报告](CAPACITY_REPORT.md)。
