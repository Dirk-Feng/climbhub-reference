# 商城、活动、经营分析 API

保留 [原交易接口](COMMERCE.md)。以下相对路径统一加 /api，GET 为默认动词。日期为北京时间 ISO 本地时间，金额为整元。分页参数 page 从 1 开始，size 默认 20，最大 100。所有写请求均在服务端校验登录、角色和归属。库存单位为张。

```ts
type Page<T>={items:T[],page:number,size:number,total:number}
type Item=Product & {shopName:string,hidden:boolean,stock:number|null,sold?:number,remaining:number|null}
// 旧 Product 上增加以上字段。stock 普通总配额，null 不限，remaining 为剩余。
type Campaign={id:number,revision:number,productId:number,product:Item,shopId:number,title:string,price:number,start:string,end:string,stock:number,sold?:number,remaining:number,limitPerUser:number,enabled:boolean,hidden:boolean,status:"UPCOMING"|"LIVE"|"SOLD_OUT"|"ENDED"|"DISABLED",revenue?:number}
type TicketOrder=Order & {shopName:string,type:string,productId:number,campaignId:number|null,campaignTitle:string|null,status:"PAID"}
type Report={sales:number,orderCount:number,visitCount:number,reversalCount:number,validCount:number,trend:{date:string,sales:number,orders:number,visits:number}[],exceptions:{id:number,shopName:string,kind:string,detail:string,at:string}[]}
```

## 消费者和公开接口

公开商品、场馆和活动接口省略 sold 与 revenue，含内嵌商品。商家和平台管理接口可见这两个字段。限量活动展示总配额与余量，用户可据此推算售量。

- /public/products?shopId=&type=&page=&size= → Page<Item>，/public/products/{id} → Item。售罄但仍在架产品可见，普通购买 /pay 使用原接口。
- /public/campaigns?shopId=&page=&size= → Page<Campaign>；/public/campaigns/{id} → Campaign。详情内嵌 product，商品普通配额与活动专属配额相互独立，活动沿用商品权益。活动时间 [start,end)，固定演示时钟不走动。1 号活动为甲店进行中活动。2 号乙店预告。
- 登录岩友 /campaigns/{id}/eligibility → {eligible:boolean,status:string,bought:number,limitPerUser:number}，status 同 Campaign，已达限购为 LIMIT_REACHED。
- 登录岩友 POST /campaigns/{id}/buy {productId,price,revision,productRevision,requestId} → {card:Card,replay:boolean}，revision 为活动版本，productRevision 为内嵌 product.revision，price 为活动价。确认模拟支付同步发卡。按钮提交期间显示处理中，超时请保留请求编号重试。失败返回 HTTP 409 + message 或可重试 429。
- 登录岩友 /orders?page=&size= → Page<TicketOrder>，/orders/{id} 或 /orders/request/{requestId} → {order:TicketOrder,card:Card}，仅本人，404 表示暂无成功记录。
- /wallet 新增可选 page,size，默认最近 50 张/条，返回增加 cardCount 与 visitCount。

## 商家

- /merchant/{shop}/products 仍返回数组 Item[]。维护产品时无需回传新增字段，库存单独设置。POST /merchant/{shop}/products/{id}/stock {stock:number|null,revision:number} → Item。库存为普通总配额，不低于已售。stock 必填，显式传 null 恢复不限量。
- /merchant/{shop}/campaigns → Campaign[]。POST 同路径 {id?,revision?,productId,title,price,start,end,stock,limitPerUser,enabled} → Campaign。新建不传 id；编辑必须传 id,revision。活动总库存 1~1000000，限购 1~20；活动价不高于原价。已有订单后 productId、价格、开始时间和限购不可改，剩余可调整，stock 不低于已售。
- /merchant/{shop}/ledger?orderPage=&visitPage=&size= 原结构，明细按页返回（默认 20），订单增加 TicketOrder 字段，总计按全部记录计算。/merchant/{shop}/members?q=&page=&size= 原数组结构，默认 50。
- /merchant/{shop}/analytics → Report。统计累计，trend 最近 7 个自然日，exceptions 包含近期撤销、低库存等记录。

## 平台

- /platform/products?shopId=&page=&size= → Page<Item>，/platform/campaigns?shopId=&page=&size= → Page<Campaign>。含停售和被隐藏。POST /platform/products/{id} 和 /platform/campaigns/{id} {hidden:boolean,reason:string} → {ok:true}，原因必填。
- /platform/orders?shopId=&orderId=&page=&size= → Page<TicketOrder>，/platform/analytics → Report。

## 业务边界

- 商城销售可核销的攀岩票和卡。一次请求固定购买一张，模拟支付成功即发卡。体验者从商品详情确认后，前端保留 requestId，HTTP 超时可先按 requestId 查单，再带原请求体重试。结果查询返回 404 只表示当前没有已提交成功记录，并不排除首个请求仍在进行中。
- 销售总配额与促销总配额独立。比如普通票已售罄，已经给活动单列的十张仍可继续销售。普通票的总配额允许设为 null，表示不限量。活动商品下架、商品被治理、售价降至活动价以下或主体停用，会一并停止公开销售相关活动。平台恢复显示不会自行开启商家已停用的商品或活动。
- 关联商品不可替换。活动购买按当前商品版本取得权益，价格取活动版本。历史订单保留当时的名称、类型、次数、期限、销售店 ID、活动编号与标题，适用店保存在 card_scope。后续调整仅影响新交易。已售活动不得修改开始时间、单价、限购，允许增补库存、调整结束时间和停用。库存按已支付张数扣减，撤销到店不会释放库存。
- 普通商品和活动返回的 revision 在配置、配额、平台治理变化时增加。自然成交只增加 sold。若成交也增加版本，来自同一份页面快照的第二个买家就可能因首笔成交被错误拒绝。
- 到店核销按整张卡共享同一剩余次数。首次激活截止和激活后的过期时间都不含终点。过期后原店仍能撤销，全部撤销时恢复原始截止，若截止已过，卡仍不可核销。
- 商品、活动和会员分页均从第 1 页开始，订单及到店对账各自翻页。点评明细和平台评价列表支持 page、size，默认 50 条，分组统计仍覆盖全部有效数据。商家商品和活动编辑页保留数组兼容原入口，每店数据量应保持适中。
- 报告用销售店汇总订单，以使用店统计到店，撤销从原到店日的净到店中扣除。异常项中的库存余量时刻为报告查询时刻，撤销时刻为实际业务事件时间。财务和营业指标直接读取 MySQL，Kafka 的日销售投影用于独立异步验证。

## 请求与事务

```mermaid
sequenceDiagram
  participant C as 消费者
  participant G as Spring Security
  participant L as CommerceAdmission
  participant S as CommerceCheckout
  participant D as MySQL
  C->>G: Bearer + 请求编号 + 价格与版本
  G->>L: 受控岩友登录
  L->>L: 活动 Lua 计数及本地并发上限
  L->>S: 同步调用并启动事务
  S->>D: 复核会话、快查售罄、锁买家、查幂等回执
  alt 已有同一请求
    D-->>S: 原订单、当前权益
  else 新交易
    S->>D: 锁商品与活动，再检查时间、配额、版本和限购
    S->>D: 扣减、会员、订单、卡、范围、两条 Outbox 和审计
    S->>D: 提交，异常则全量回滚
  end
  S-->>C: 成功回执或明确拒绝
```

`CommerceApi` 仅负责 HTTP 映射及分页输入。`CommerceManagement` 处理商家和平台写操作。`Commerce`、`CommerceAnalytics` 组装查询视图。`CommerceRedeem` 与 `CommerceReviews` 在同一张卡上协调使用、撤销与点评。SQL 集中在 MyBatis 的 `CommerceStore`、`CommerceCatalog`、`CommerceReports` 和 `CommerceFeedback`。

### 交易一致性

1. 先由 Spring Security 校验登录角色，再在服务事务里用共享锁复核会话。查单以会话用户作为唯一身份输入。商家管理以服务端校验的 shopId 和 orgId 为界。
2. `READ COMMITTED` 下先锁买家，再查 `(consumer_id, request_id)`。回执里的商品、活动、单价须与请求匹配，防止普通购票与抢购相互复用编号。锁同一买家会串行化其多个商品请求，代价是高频个人购买的排队，收益是未建会员以及跨店支付重试行为简单一致。
3. 先锁商品，再锁活动。普通销售独占商品行，活动仅共享锁商品，独占相应活动行。数据库条件 UPDATE 要求售量小于配额且时段满足，影响行数须为 1。订单保存限购序号，`(campaign_id, consumer_id, quota_no)` 唯一。V11 的复合外键把序号上限绑定到活动实际限购，CHECK 保证下单序号不越界。如此，两个进程都读到旧资格时数据库仍能拦住重复占用。
4. 同一数据库事务完成会员建档、模拟付款事实、权益发行、范围快照、审计、通知和统计两条 Outbox。消息发布和消费由独立组件异步完成，消费失败不修改已发行权益。这里没有未支付状态、库存预占或超时取消任务。发卡失败直接回滚事务，重试用原请求编号重新执行。原处理已提交且响应丢失时，重复确认不会再次发卡或生成消息。

### 抢购流量控制

`CommerceAdmission` 在拿到事务连接前执行 Lua，以 `chref:promo:rate:<活动ID>` 原子计数，首次写入设置 1000 ms TTL，遇到无过期时间的异常键重新设 TTL。默认每个窗口最多允许 300 次新购买尝试，可通过 `demo.flash.limit` 调整。接近窗口边界的瞬间请求量可能超过平均速率，不能把它当作精确滑动窗口。重试也计流量，但已有付款回执仍可返回。Redis 连接异常时增加降级计数，走本地并发控制和全部数据库校验。

单实例公平信号量限制同时进入抢购事务的请求为 4，等待上限 8 秒，避免一张热门活动行占满 HikariCP。它对同实例的不同活动共用配额，可能拖慢其他活动。查询已提交快照时，如果商品、价格、版本、时间均匹配，活动已售罄且该用户没有相应购买记录，允许直接返回售罄。无法确定则进入普通锁定流程。Redis 不存库存、不保存支付资格，任何路径都不能凭计数成功发卡。

`DIRECT` 只在实验专用活动行通过 SQL 配置，走相同的安全过滤与事务逻辑，省略 Lua、信号量和快速拒绝。任何 HTTP 参数都不能打开该模式。保留两种路径，便于比较控制请求压力的收益及额外往返成本。

### 查账与演示命令

在参考工程根目录、固定演示时间、两台 JVM 和反向代理已启动时运行。脚本会创建独立的实验主体、门店和合成用户，实验结束后停用该主体，撤销合成登录并下架。历史订单、权益、审计和事件仍可对账，平台累计指标也包括实验订单。希望演示数据整洁时先运行实验，再按 README 的明确重建步骤恢复数据。不要在执行故障实验或数据重建的同时压测。

```sh
python3 tests/commerce.py
python3 tests/market.py
# 用主启动脚本重启 Java 双实例，保留同一 MySQL 卷
python3 tests/market.py --restart-check
python3 tests/flash_benchmark.py --extended --repeat 3
```

原始实验 C 输出为 `evidence/performance/c.json`。重跑会覆盖该文件。每轮用线程屏障同步发起独立 HTTP 请求，记录实例、结果类别、耗时和订单号，按最近排名法计算 P50、P95、P99。吞吐包括正常售罄，成功发卡速率单列。仅统计这批突发请求的端到端耗时，进程和连接池取前后两次观测值，不能解读为峰值。每轮另行核对库存、会员限购、订单、权益、范围、Outbox 和消费积压。登录凭证只在测试进程内生成，向数据库写入其摘要。

## 实验 C 首轮记录

原始数据保存在 [c-shared.json](evidence/performance/c-shared.json)，独立验收见 [market-assertions.txt](evidence/performance/market-assertions.txt)。首轮从提交 `ee49db9` 构建后端。驱动脚本在采样前修复了一处 Prometheus 数值解析错误，故原始记录的 `gitTrackedSourcesDirty` 为真，脚本与后端源码合并摘要为 `b9d5b75fe05d1c86d2cb4499d6ae10622b40c3754dbaa1b9bf200f46b209e3ac`。若后续独立环境重测，新的结果保存在 `c.json`，与此处数据分开。

本次云环境为 x86_64 Linux，CPU 配额 4 核，内存上限 16 GiB，MySQL 8.4.13，Python 3.12.14。实验开始时库内有 22 张订单。本次另建专属主体与 200 名会员，避免首次注册随机落在某个方案。经 Caddy 将流量平均分到两个 Spring Boot 实例，每实例最多 16 个数据库连接。两方案各用 30 个客户端预热一轮。正式对比按每个并发档、每种路径各三轮交替执行，每轮开启全新活动，每人限购一张，每轮总库存 10 张。三轮各列取中位数，总时长与 CPU 秒数取三轮之和，均不包括预热。延时单位为毫秒。

| 同时请求 | 路径 | 请求/秒 | 发卡/秒 | P50 | P95 | P99 | 三轮耗时 s | 两 JVM 合计 CPU s |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 100 | DIRECT | 48.91 | 4.89 | 1142.7 | 1960.7 | 2003.0 | 5.312 | 9.47 |
| 100 | GUARDED | 63.31 | 6.33 | 1317.4 | 1507.5 | 1536.1 | 4.657 | 8.88 |
| 200 | DIRECT | 150.93 | 7.55 | 885.2 | 1258.0 | 1271.6 | 4.736 | 11.41 |
| 200 | GUARDED | 136.03 | 6.80 | 1166.8 | 1305.6 | 1328.6 | 3.995 | 8.36 |

12 轮正式测试共 1,800 次请求。每轮恰有 10 笔成功、10 张卡、20 条 Outbox，正常售罄分别为每轮 90 或 190 次，购得比例 10% 或 5%。系统错误、限流、超售、超限、缺失卡或卡范围、超时未消费事件均为零。独立验收另外验证了同号并发、限购冲突和限流，通过数据库触发器在卡范围写入时制造外键失败，确认配额、订单、权益和 Outbox 一并回滚。重启双实例后，实验最后一份库存的已付款订单在两台服务均可读取。

这组数据的限制很重要。测试和服务运行在同一台机器，当时还有助手评测与其他开发负载，内存采样最高约 11.1 GiB，包含测试客户端及其他进程。100 并发时加入流量控制后中位吞吐较高、P95 较低，但 P50 较高。200 并发时中位吞吐反而降低，三轮累积 CPU 秒数较少。额外 Redis 往返、SQL 预判和本地队列有成本，且短促突发会受 JIT、线程调度、背景任务及连接池状态影响。这里不能推断稳定的加速倍数或生产服务容量。

### 实际排错记录

- 第一次迁移 V8 时 MySQL 返回 `Column check constraint ... references other column`。售量校验要同时读 stock 与 sold，改用表级 CHECK 后，V8 与其后迁移均执行成功。用 100 抢 10 验证没有超售，额外通过非法 SQL 验证 V11 的额度约束。
- 第一次采集 Prometheus 时，指标标签的内存池名含空格，`line.split()[1]` 读到了 `Eden`，驱动在正式采样前抛出 ValueError。改为从行尾分离数值后，两种路径共 14 个批次完整执行。
