# V1.1.2 后端工程审查

适合长期学习的主线是一次消费决定在不同边界里的含义。浏览器记录用户意图，Java 校验身份和权益，MySQL 决定是否成交，消息消费者更新可重建的读模型，调用方用原编号消除不确定性。建议沿一次真实失败逐段核对。[交付矩阵](V1_1_2_DELIVERY.md) 给出各项实际状态。

## 模块边界

保持 Spring Boot 模块化单体。HTTP 路由、应用服务、MyBatis Mapper 与少量 JdbcClient 分工，跨进程仍使用同一库。下列源码相对 [src/main/java/hub](src/main/java/hub)。多节点处理故障和并发的必要性明确，交易与卡券目前共享一个提交边界，拆库会产生新的补偿协议。

| 业务 | 入口与裁决位置 | 审查判断 |
|---|---|---|
| 账户、员工与权限 | Identity、security/AccessPolicy、SessionDirectory、Auth、Governance | 登录只持有令牌摘要。普通 GET 使用本次过滤器身份，写请求进事务后重新核对会话和主体。品牌只用于展示。OWNER 限 org，SHOP 还限绑定店，平台不能替消费者购买。保留事务内授权和审计，即使增加读开销。 |
| 场馆、墙区、营业和排班 | Operations、Explore、Discovery、Venues、Schedule、VenueCache | 保留读快照和纯时间规则，动态条件按实际命中数分页。先过滤发布、主体和可售状态，再使用带版本的排班。跨 HTTP 页没有同一快照保障。 |
| 交易、商品和会员 | CommerceApi、CommerceManagement、CommerceCatalog、OrderSubmission、CommerceCheckout、CommerceStore、CommerceMembers | 交易入口的背压和代理内原子写分离。以主体和消费者唯一键决定会员归属，售出时复制权益范围。普通库存与活动名额分别扣减。范围与余额需按实际卡查，不能按可售商品倒推。 |
| 核销、评价与统计 | CommerceRedeem、CommerceReviews、CommerceReports、CommerceAnalytics | 原卡行串行化各店的核销、取消和撤销。校验会员、订单、店和操作者，拒绝也可形成持久决定。评价依赖到店事实，撤销后重新计算。销售店和使用店是两种统计维度。 |
| 消息和重建 | SaleEvents、messaging 下的 EventStore、KafkaDelivery、BoardWorkers、ReportRecovery | 本地事务写两类事件。异步通知与日报允许暂时滞后。按事件幂等，重建取原订单。列表、汇总与单笔钻取分别表达允许的时间差。 |
| 助手 | GuideAccess、GuideBridge、GuideReadDeadline、assistant/runtime | 授权生命周期与 HTTP 传输独立。Python 通过受限工具读事实，Java 校验身份并掌管摘要。不得让模型直接构造购买、核销命令。 |

## 决定修改的部分

### 1. 在交易外等待，在事务内只做有必要的事

[订单 32](evidence/v1.1.1/load1/spans.jsonl.gz) 的 617c1b56 在 auth 约 11.93 秒、取商品约 9.69 秒、audit 约 10.41 秒、issued 约 6.86 秒，txend 46.26 秒。阶段有包含关系，不能直接相加；取商品阶段还含 JDBC、网络和调度。第二轮两例商品锁阶段 503 与第一轮的客户端无响应是不同结果。

- 原普通购买没有独立并发上限。现在每 JVM 在 OrderSubmission 代理外公平等待，8 个许可，最多等 3 秒。被拒绝或中断返回 503，中断标志复位。事务提交、回滚或异常后 finally 释放。只有 MySQL 1213 且 SQLState 40001 的明确牺牲者最多重进一次事务。这一层不能保护更早的登录过滤器，8 个许可也没有预留物理连接。与抢购、消息和助手叠加后仍可能用满 Hikari 的 16 个连接。
- 商品与活动的锁序、受影响行数、会员 upsert、订单和卡键、范围复制、两条 Outbox 和审计留在一个事务中。首笔发卡直接从锁定的商品和已写入的微秒精度字段构造 Balance，保留一次已复制范围查询，省掉重新联查卡、订单、店的一次 SQL。重放仍回库取**当前**余额与激活状态。若今后触发器或默认值改变快照，必须更新映射和回执等值测试。没有测得可承诺的响应时间收益。
- 原先 sessionStorage 会随标签关闭消失，权限错误又可能掩盖先前未知结果。新 [paymentRecovery.ts](web/src/market/paymentRecovery.ts) 按买家、请求号保存必要报价并兼容旧会话。存储失败禁止发起新 POST。恢复时校验订单、卡、会员、商品、价格和活动。原号 GET 404 只是当时没查到。普通购买在买家锁内查过原单后，明确业务拒绝才附 PURCHASE_REJECTED，通用 409、代理错误等保留原号。浏览器持久化依赖同一 origin，不能覆盖换机、清空站点数据或同时开两个独立新意图。演示库重建后应换浏览器上下文，避免旧报价与复用的演示账号混淆。

### 2. 将时限变成可验证的接口

[core9](evidence/v1.1.1/core9/guide.jsonl.gz) 中 f4caff06 的找馆耗时 3140.32 ms。Java 对外 200 与 Python timeout 可以同时成立。原始子读缺少路由及首部前可用的逐次编号，无法准确分配 SQL 与调度耗时。

Java 用 Timebox 提供业务时间，System.nanoTime 管本进程剩余预算，跨同机进程发送真实截止毫秒及相对预算。新 ReadAttempt 记录读取阶段和过期量，ContextVar 让同一工具下的多次尝试共用截止点，finally 恢复上下文。单次 2 秒、工具 3 秒、离线 9 秒与 Java 最大 30 秒保持不变。GET 上的自限头只能提前结束自己的工作，不能提供授权。过期不再启动下一批 SQL，已经进入 JDBC 的语句并无强制取消保证。保留六个 JVM 许可、十二个 Python 席位、HTTP 客户端复用和显式关闭。见 [助手报告](ASSISTANT_STABILITY.md)。

### 3. 测试本身也需要隔离

旧版共用 browser.json、市场和快照文件，商品页和消息页还消费上游订单。现在 [acceptance.py](infra/acceptance.py) 列出必跑步骤，开始即建立唯一目录，每步原子更新报告。主流程未完成只阻塞它的购买追踪。市场失败阻塞跨店追踪和两次市场重放。指标和助手追踪仍独立执行。主流程、商品、事件、关闭标签后查单、核销和核账均保留失败资格。安全就绪前提失败时停止使用未验证栈。报告中的 running 表示进程尚未完成或中断，不能当作 passed。

[desk.py](tests/desk.py) 原实现把 docker exec、命令行启动和首个 SELECT 放在同一个 8 秒窗口，启动失败又可能被清理超时覆盖。现分开临时账号准备、TLS 建连、只读预检、持锁连接和观察循环。仅给当前库三张表及 performance_schema.data_locks 的 SELECT。锁仍由真实 MySQL 执行。Node 进程用有界读取和分级退出，清理异常保留在首错上。TLS 用容器自签名且未验证主机身份，仅限本机。强制终止宿主后仍需检查临时账号及遗留锁。

本轮完整验收还抓到前台脚本撤错流水。旧脚本取会员卡第一行，再在整行等 #6。恰好卡号也是 6，表格刷新前选中了流水 5。两个 JVM 查回的持久决定与业务执行一致。[修正后的定位](web/desk.e2e.mjs) 把会员、卡与流水分别校验，并在撤销前复读确认框。对账要同时验证处理的对象、余额和幂等性，不能只核聚合数。

## 有证据支持继续保留的设计

- **SQL**　MyBatis 参数绑定、record 投影和批量查范围便于检查往返。会员到店用 `(member_id,id)` 游标，不因翻页把全部卡拉回内存。活动和普通购买按买家、商品、活动顺序裁决，唯一键约束跨进程重放。商品锁缩短仍受审计与发卡影响。后台订单仍有 OFFSET 和 COUNT，需有深页样本再改。历史执行计划见 [数据库报告](DATABASE_OPTIMIZATION.md)，本轮无新增索引或改写迁移。
- **Redis**　版本由 MySQL 决定，旧排班晚回填只进入旧 key。多店批量 MGET，单缺失用 JVM 内 CompletableFuture 合并，等待 200 ms，分布式锁等待 150 ms、租约 3 秒，获取后复查。未得锁或 Redis 异常可旁路回源，故障退避 2 秒不能阻止多节点同时回源。库存和权限仍由 MySQL 裁决。会话也在 MySQL，切勿假定 Redis 清空即可撤权。详见 [缓存和限流](REDIS_DESIGN.md)。
- **Kafka**　Claim 用 SKIP LOCKED 领取最多 32 条，12 秒租约，版本约束过期回调。发送确认只标记 SENT。KafkaDelivery 的发送回调仅归集结果，调度线程结算。消费事务写回执、通知或日报及 DONE 后再返回给容器确认 offset。重试耗尽检查版本后落死信，无效载荷另记拒收，重放和重建需审计。这依赖数据库幂等，允许重复投递。[历史故障证据](KAFKA_RELIABILITY.md) 仍有效，单 broker 不能给出高可用保证。
- **并发**　BoardWorkers 每实例最多 8 个请求，聚合线程池 4 工人、4 队列、AbortPolicy；虚拟线程模式另限 4 个聚合。任务只传播 trace，不能复制事务、安全上下文或 Servlet 对象。汇总超时保留列表并置 partial，不能用 0 冒充完整总数。取消 future 不能证明 SQL 已停，仍需要语句上限。PreDestroy 关闭执行器。未用虚拟线程替换全部阻塞请求。
- **Java 表达**　保留 package-private 模型和 record，枚举用于有限的核销、事件状态。金额是整元整数，切勿扩成真实支付时直接接浮点。业务时间与 UTC 租约分离。统一的 Fault 与 HTTP 语义保留，新增拒绝码只对应普通交易明确裁决。无需给所有历史 API 套新响应格式。

## 仍值得亲手改的地方

1. CommerceStore 的读写接口仍较宽，CommerceApi 汇集多个子域，CommerceReports 同文件有服务。按下一次真实变更先分离订单读模型，保留原事务入口并用查询次数与行为测试复核。跨包调整前检查 MyBatis 扫描、Spring 代理、包可见方法与映射。
2. 部分表状态仍用字符串，Python/Java 之间有 JsonNode 与动态集合。给新接口加窄 DTO 与契约测试，防止未知值静默变成成功。通用错误码、跨设备未决订单、共享资源预算与用户级公平性尚未统一。
3. 可借鉴可重放命令、约束、事务事件、状态机、负面测试和观测设计。演示登录、明文演示配置、单机网关、同机时钟、单 broker、固定活动和实验注入只适合本项目。生产仍需支付对账、密钥管理、传输身份、容量预算、隔离部署、容灾、隐私策略与审计。
