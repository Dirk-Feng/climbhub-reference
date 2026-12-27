# 工程决策记录

下表从约束、候选方案和代价倒推到具体代码与可以推翻结论的实验。Java 文件路径相对 `src/main/java/hub`。这些选择面向本机演示与研究，尚未经过线上流量检验。

## 1. 用单体维持本地交易原子性

多门店共享会员、卡和销售快照。拆成订单服务、库存服务和发卡服务需要跨库协议，直接沿用第一轮的 HTTP 层大事务又很难验证权限边界。采用单个 Maven 应用，Controller 绑定请求，应用服务划事务，MyBatis mapper 和 JdbcClient 访问事实。发卡依赖和 Outbox 都在同一 JDBC 事务。代价是同库部署，包之间仍存在编译时依赖，治理模块还有内联 SQL。见 CommerceApi、CommerceCheckout.issue、SaleEvents.record。用 tests/commerce.py 和 tests/market.py 在写入卡范围时制造外键失败，检查前面的扣减和会员写入是否也回滚。

## 2. 可撤销的共享会话

店长换任、主体停用必须立即阻断下一次写入。自包含 JWT 需要撤销表或接受短暂过期窗口，Redis 共享会话要求处理不可用和持久化。选择安全随机 Bearer，数据库只存 SHA-256 摘要，8 小时过期。Spring Security 每次查身份，写操作在事务中再查并持锁，改密和停用删除关联会话。代价是每次登录态请求增加 SQL，数据库中断时不可继续授权。登录限额按账户，可能被恶意消耗，真实公网还需来源级防护。见 security/AccessPolicy、SessionDirectory、LoginBudget、Identity、Governance，验证 SecurityIT、tests/governance.py、experiments/coherence.py。

## 3. SQL 距离排序，领域层计算营业条件

第一轮先逐店读取再在 JVM 排序截断，结果无法翻过第 50 家。空间列与索引适合大地理数据集，完整排班用 SQL 表达会重复实现跨日与覆盖规则。当前 MySQL 做公开、城市、设施、价格、Haversine、距离并列按 ID 排序。无动态条件直接分页，有动态条件按 100 家扫描并只对匹配行计数。用 IN 取规则、换线、墙区、商品和范围。深页仍需扫描，城市内距离排序没有空间索引，设施 FIND_IN_SET 不适合极大数据。见 Venues、Discovery、Schedule，验证 experiments/database.py、tests/schedule.py、SecurityIT。

## 4. 缓存可复用输入

缓存最终 OPEN 结果会在跨时段时过期，先删后写遇到并发旧读取还会回填。选择事务内递增 schedule_version，Redis 存对应版本的原始排班并引入 TTL 抖动。商品、价格、可见性每次取数据库当前快照。未公开 ID 的代价止于一次查询。代价是每次仍查库，旧版本占内存直至过期，绕开 Operations 的直接改库不保证递增版本。见 Operations.changed、VenueCache.read 与 V7，验证 experiments/coherence.py、experiments/reads.py 和 evidence/agent/regression.py。

## 5. 跨进程合并热点读，行锁保护扣次

synchronized 无法合并另一 JVM 的回源请求。用数据库写锁合并读会占住业务行。单键缓存缺失才尝试 Redisson tryLock，锁内再次读，列表多键按批回源。超时、租约到期、持有者退出只增加额外查询。短时故障绕过 Redis。锁在读事务结束前释放，版本隔离仍然成立。极端情况下等待锁会占 Hikari 连接。核销涉及不可重复的余额变化，使用卡行锁，由同一 InnoDB 事务提交。见 VenueCache、CommerceStore.lockBalance，验证 reads.py 的 expiry、tests/market.py 的双节点抢最后一次与撤销。未单独强杀持有 Redisson 锁的线程。

## 6. 买入即支付，数据库负责最终限购

如果先扣 Redis 后建单，就需要持久化预占请求、释放超时库存并处理 Redis 和消息之间的缺口。这里没有真实支付等待，选择请求内完成模拟付款、库存、发卡和事件。保留 DB 直接路径作对照，正式演示路径在 DB 前用 Lua 原子计数并设 TTL，同 JVM 用 Semaphore 限制进入热点事务的并发。Redis 不可用仍须通过数据库。活动和普通配额独立，锁后复判销售时钟，复合外键和 CHECK 把限购槽位限制在活动上限内。代价是热活动行串行，限流也可能拒绝合法流量，已售活动不能任意改变配额规则。见 CommerceAdmission、CommerceCatalog、CommerceCheckout、V8/V11，验证 tests/market.py、tests/flash_benchmark.py。

## 7. 请求重放与再次购买分开

客户端无法通过网络错误推断支付是否提交。每次确认生成请求编号，保留至查清结果。锁消费者后以消费者和请求号查原订单，匹配商品、金额和活动，复用返回原卡，冲突返回 409。报价版本防同价权益变化。交易事实没有部分失败状态。代价是同一买家不同商品也会短暂排队，旧客户端不传普通票 revision 时只能防金额变动。见 CommerceCheckout.replay、web/src/market/checkout.ts、web/e2e.mjs 的响应中断实验，另有 tests/commerce.py 的双请求断言。

## 8. 撤销记录保留历史

直接删除 visit 或仅加回一次余额不能回答最早激活日是否变化。以 reversal 追加纠错，原店、原卡、操作者、原因可查。在同一卡行锁内从有效流水重算余次与首次激活，评价按有效流水和治理状态展示。订单、日报与销售快照不随撤销变化。时间卡高频核销时重算成本随该卡历史增长。见 CommerceRedeem、CommerceStore.recompute、CommerceReviews，验证 tests/commerce.py、tests/reconcile.py 和 WEB.md 新主体账本。

## 9. 同事务事件与幂等投影

在提交前发 Kafka 可能消费到回滚的业务，提交后直接发又存在进程退出窗口。Outbox 每笔支付两行，双调度器租约领取，提交后发送。业务效果和唯一回执原子写入，之后才提交 offset。消费失败有限重试并隔离，平台重放有审计。代价是额外写放大、轮询开销和暂时不一致。未建设长期归档和多机高可用，错误信封隔离记录不能用于恢复不存在的订单。见 messaging/EventStore、KafkaDelivery、V10/V12。比较 experiments/delivery.py，故障证据见 evidence/performance/faults.json。

## 10. 有界的看板查询

平台需要统计积压和查看最近失败。串行两条独立 SQL、共享 commonPool、专用池三者中选专用 4 线程、16 槽队列执行明细，调用线程执行汇总。授权先于任务提交，后台不访问请求代理、不传播事务。连接池每节点 16 条，拒绝和超时返回 503。取消 Future 不能可靠打断 JDBC，查询另加 MySQL 时间提示。代价是并发时看板两块可能来自不同快照，额外争用连接。见 messaging/EventConsole.java 内 Projections，验证 experiments/reads.py 中 parallel 两种参数逐字段等价。是否默认开启应以实测重估。

## 11. 受控工具与跨节点只读授权

单机内存 grant 不适用于轮询代理，转交消费者登录令牌权限过宽。Java 保存会话绑定的线程、版本和授权摘要。一次授权只读本人有效次数卡，35 秒上限，完成后回收，后续轮可撤销，传错身份拒绝。Python 只接收必要投影。代价是每轮至少一次数据库读写，超时后要重试。见 GuideAccess、GuideBridge、SecurityIT 和 evidence/agent/evaluate.py。

## 12. 运行时选择与可检验的模型自由度

纯规则在多轮撤销和自然表达上脆弱，无边界工具循环又容易漏硬条件。用 LangGraph 明确状态转换，真实适配器读取脱敏原文并自主选择工具，Pydantic 和 Java 事实限制入参、候选、时段、预算及最终依据。工具全量暴露容易对照，动态暴露节省定义空间但可能减少可见选择。离线策略负责确定性测试，模型开放能力需另行评测。见 assistant/runtime 下的 harness、policy、tools，验证 assistant/test_runtime.py、evidence/agent/evaluation.json 和 [设计说明](AGENT_DESIGN.md)。

## 13. 将核销意图与当前余额分开

店员重试时，余次变化可能来自另一笔合法到店或撤销。不能用「最近几分钟是否用过」代替意图判断。前端在首次写入前保存原编号，存储失败停止发送，按操作员和原门店查证。多义搜索保留两个匹配，只有明确选择才出现可核销的卡。业务上允许同一人当天再次进馆。一个新编号代表一次独立确认，不做全设备去重。对比 [旧版](evidence/round3/desk/before.json) 和 [新版](evidence/round3/desk/after.json)，代码从 web/src/workspace/redemption.ts 到 CommerceRedeem.result、CommerceStore.submitted。

## 14. 批量写适用范围，缺一行回滚

过去 N 个范围逐店查归属、逐条插入。商品最多可选 100 店。现在 CommerceManagement.validateOffer 先校验非空、无重复和销售店，CommerceStore.assignScope 在同一事务中执行一次受 org_id 约束的 INSERT SELECT。插入行数必须等于输入集合大小。跨主体、门店不存在等失败会回滚前面已执行的商品更新和旧范围删除。代价是拒绝请求有短暂写锁和可能的自增空洞。tests/commerce.py 对被拒的编辑逐字段复查原报价、版本和范围。这里只比较语句数量，未测整次编辑的时延。

## 15. 用实际提交点界定回滚证据

tests/market.py 的 card_scope 外键失败发生在事件写入之前。CheckoutIT 使用独立 MySQL，先迁到 V6，再启动应用。没有包住请求的测试事务。Spring 事务管理器仅在本次 ordinary 提交前运行监听器，确认一名会员、一份已售、一单、一卡、两条范围、NOTICE、REPORT 与审计均可见，再抛 Fault。请求返回 409 后重新读库，移除监听器，以原请求成功购买并重放。没有提供可通过 HTTP 启动的测试开关。该用例验证普通购买整个事务，活动扣减由单独的真实活动测试验证。

## 16. 缓存合并与平台排序

单机合并与跨 JVM 协调各解决一层竞争。VenueCache.one 按门店和版本复用并发中的只读结果，先完成或失败再移除 Future。另一节点可先写回 Redis，即使等锁超时也再读一次。读连接仍可能等待，批量查询保持一次回源，不能据此承诺只查一次。单测覆盖等锁超时后命中及首个请求失败后的槽位清理。

平台默认查询要求失败优先，其余状态统一按事件编号倒序。直接 ORDER BY status 会改变顺序。V13 的虚拟列只区分是否失败，二级索引提供反向扫描。更新状态时有索引维护成本。精确查单走已有订单与种类唯一键，事件和订单投影用同一可重复读快照。全局页仍用有界线程池并行读取，允许两个瞬间略有差别。详见 [性能](PERFORMANCE.md)。
