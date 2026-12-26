# 用真实证据讲 ClimbHub Reference

项目由 AI 在独立私有仓库中实现和实验。可以按下列路线阅读、演示并独立做实验。没有亲手做过的环节请说明来源，不要声称自己编写了全部代码、承担商业运营或处理过线上流量。

## 30 秒版本

> 这是一个由 AI 实现、可本机复现的多门店攀岩参考工程。我可以现场演示商家换线如何改变推荐，以及甲店卖出的最后一次权益如何在两家店间安全竞争。订单和权益在 MySQL 一次提交，Kafka 异步产生通知和日报。项目保存了双实例竞争、故障恢复和离线 Agent 对照数据。接下来可以挑一个场景看断点和数据库结果。

## 两分钟版本

> 攀岩馆经营有两个容易混淆的关系。第一，同品牌不意味着同一经营主体。第二，销售店和到店可能是两家店。参考项目把会员归到主体，购买时给每张卡保存价格和适用店快照。核销时，两个 JVM 都锁同一张卡。原店撤销会重算首次激活、余次和评价资格，销售金额保持不变。
>
> 抢购采用模拟支付即时确认。Lua 负责访问速率，信号量避免单个活动占满连接池。MySQL 在锁内判断时窗、限购和库存，发卡和两条事件同一事务提交。可以让 Kafka 暂停，看订单和卡先落库，然后观察消息补发。还可以在消费提交后、确认位点前终止进程，检查重投和回执。这里有个值得讨论的结果，异步实验的请求尾延迟比同步更高，收益主要是隔离故障和追踪恢复。
>
> 另一条演示线是找馆助手。把云栖馆适合练平衡的墙设为换线，原问题的答案会改变。模型接入层和工具运行时分开，Java 只发短期读卡凭据，工具每轮复查事实。动态工具缩小了定义体积，两组调用数相同。本次没调用真实模型，因此离线结果只验证预设任务和执行控制。工程来自 AI，我会明确哪些实验和改动是自己另外验证过的。

## 三条源码路线

| 岗位 | 顺序与断点 | 当场观察 |
|---|---|---|
| Java 后端 | AccessPolicy.BearerFilter → Auth.require → CommerceAdmission.buy → CommerceCheckout.campaign → CommerceStore.issueOrder → SaleEvents.record | 看非用户被拦截，比较重试返回原卡与新请求命中限购。线程暂停会改变时序，竞态数字应另跑无断点测试 |
| Java 全栈 | web/src/market/checkout.ts → CommerceApi → CommerceRedeem.verify / reverse → CommerceReviews → messaging/EventConsole | 保留支付请求号，重载查单，对照销售店和核销店，撤销后重新打开评价。web/e2e.mjs 有可复跑的回包丢失场景 |
| Python Agent | GuideBridge.exchange → GuideAccess.begin → assistant/runtime/harness.py 的 prepare、choose、dispatch、verify → tools.py 的 check / rank → answer.py | 画出一轮能看到哪些工具，检查第二轮保留了哪些条件。将换线事件放在最终复核之前，观察拒绝旧结果 |

辅助路线见 [系统图](ARCHITECTURE.md) 和 [技术决策](ENGINEERING_DECISIONS.md)。Java 文件位于 src/main/java/hub。调试时不要复制 Authorization、模型密钥或临时读卡凭据到截图。

## 有依据的追问

| 追问 | 应能现场指出的实现与取舍 |
|---|---|
| 登录为什么没放 Redis？ | security/SessionDirectory 同时读摘要、时效、启用和主体。退出、任命、停用删除会话。增加每请求 SQL，省掉跨存储撤销一致性。比较短 JWT 的失效窗口 |
| 安全过滤器已经查过，为什么写事务还查？ | Auth.session 校验 SecurityContext，写请求复核会话。避免进入 Controller 后直到提交前权限已被撤销。已开始的操作和停用存在先后顺序，锁冲突也可能返回 409 |
| 密码错误为什么还要独立事务？ | LoginBudget.take 单独提交，再进入 Identity.login。若合并事务，错误抛出会把失败次数回滚。讨论按账号限流的拒绝服务风险 |
| 会员为什么不用品牌作键？ | V3 的 UNIQUE(org_id,consumer_id)，Card 关联会员和 card_scope。在丙能查不能用，同品牌丁连甲主体卡都查不到 |
| 最后一次怎么保证只扣一次？ | CommerceStore.lockBalance 的 FOR UPDATE OF c。重复请求和竞争请求走不同分支。结合 tests/market.py 的跨 JVM HTTP 200/409、反向重放和余额断言 |
| 纠错为什么不能直接把余次加一？ | 撤销首次使用会改变激活起点。recompute 取未撤销有效流水的最早时间及总数，评价按关联有效性过滤。代价是扫描该卡历史 |
| 数据库索引是否一定有收益？ | [a.json](evidence/performance/a.json) 中 sales-range 从访问 100 行变成 9 行，user-page 两次仍用旧索引读 10 行。Explain 的成本估计与 actual rows 分开说 |
| 营业模板跨日如何分页？ | Schedule 先按自然日处理覆盖，时窗左闭右开。Discovery 分批读取，按匹配行计偏移。高偏移可改游标或预计算，但临时闭馆要立即可见 |
| 缓存写旧值会怎样？ | 读事务看同一版本，排期修改和版本号递增同事务，旧快照写旧 key。新请求也要先查主体、公开和价格。直接 SQL 改排期绕开服务会破坏这个约定 |
| 锁持有者崩溃会丢库存吗？ | VenueCache 的锁只合并读，租约到期最多重复回源。活动配额、最后一次核销在数据库行内决定。Redis 下线仍做全部最终检查 |
| Lua 成功算成交吗？ | CommerceAdmission 使用 INCR 和 PEXPIRE，获得流量预算也可能售罄。看 V11 的外键与限购槽位。若做 Redis 预占还需可靠入队、到期释放与对账 |
| 如何区分重复确认和第二次购买？ | requestId 按消费者唯一，同键查结果并核对请求语义。不同键遇活动上限应拒绝。tests/commerce.py 和 market.py 分开断言 |
| Broker 收到 ACK 为什么还需 Outbox？ | 订单提交和 broker 确认是两个持久化边界。演示 faults.json 中 BEFORE_SEND 分支和 SENT 未收到回执的重发期限 |
| 消费成功后宕机会不会重复收入？ | EventStore.apply 锁事件、回执和投影同事务，返回后再提交 offset。重投行命中唯一回执，重复计数增长，日报金额不变。没有声称端到端 Exactly Once |
| 同一个 key 保证顺序吗？ | Kafka 同分区保持追加顺序，两调度器可逆序发送，跨分区和不同组没有顺序保证。该日报是可交换增量，若加入退款需另设业务版本与状态机 |
| 为什么并行不直接用 commonPool？ | Projections 有界池隔离阻塞 JDBC，后台不依赖请求线程身份。池容量、超时、拒绝与 Hikari 一起考虑。Future.cancel 不保证取消数据库查询 |
| 如何把一次核销对应到执行日志？ | 浏览器响应 X-Request-Id → 结构化 http 日志 traceId → audit.trace_id。订单还可沿 sale_events.trace_id 和 event_id 查投影、回执及节点 |
| 工具动态暴露有多大收益？ | 打开 evaluation.json 的 full 与 dynamic，看定义字节、调用数和耗时。相同调用数只能说明定义压缩。模型质量、真实 Token 必须另外取样 |
| 模型为何不能把个人用户 ID 当参数？ | GuideAccess.cards 用独立令牌查 grant → 对话 → 登录会话 → 用户。安全测试覆盖伪造参数、过期、注销和在另一 JVM 读取。Python 没有写入口或完整登录 token |
| 为什么不把模型回复直接逐字输出？ | 进度流可立即展示，最终文本须先核候选、硬条件与证据。工具输出可能含提示注入。模型可选和比较候选，价格、时段、资格由可信结果填充 |
| 离线 63 例全过说明什么？ | 说明这组固定问题、模拟策略和业务接口配合符合预期。未验证开放表达泛化、真实供应商兼容性或真实智能水平。可在授权后按 live_review.py 独立评分 |

## 建议亲自完成的练习

1. 在独立样例上先用 SQL 预测一张卡的余次，再运行 `./demo concurrency --yes`。解释为什么重试和新请求断言不同。自行加一个撤销首次核销后跨日的用例。
2. 阅读 experiments/faults.py 后运行 `./demo faults --yes`。根据消费端 kill 的事件号重建时间线，说明处于哪两个提交之间，核对重放前后的单据数。
3. 在新分支只调整一个等锁参数，用 `./demo perf --yes` 比较 expiry 的旁路次数、P95 和连接数。重复三次，保留变慢的一组，说明结论是否稳定。
4. 新增未出现在案例集的条件组合，先写预期和拒绝理由，再改计划模型与工具参数校验。分别检查动态、全量和旧版的误差。无真实调用授权时只运行离线评测。
5. 尝试把一个旧 Vue 表单迁到 TypeScript，模拟 401、409 和丢包，增加浏览器断言。面试中只将自己完成并能解释的修改称为个人贡献。

每个带 --yes 的命令会重建参考工程专用卷。实验前留存自己的记录。已经实测、仅模拟和未验证的界限见 [验收矩阵](ACCEPTANCE.md)。
