# 交易接口与前台核对（V1.1）

分页查询、库存与活动字段参见 [商城增量契约](MARKET.md)。均以 /api 开头，JSON，Bearer token。时间北京时间 ISO 本地时间。金额整元。ID 为数字。**样例中的字符串取值以字段定义为准**。

- 公开 GET /api/shops/{shopId}/products → Product[]，销售店在售产品。商家 GET /api/merchant/{shopId}/products → 全部 Product[] 含停售。
- 商家 POST /api/merchant/{shopId}/products → Product，Body 同 Product，新增省略 id，更新必须带 id 和读取时的 revision。范围必须含销售店、同主体。单次票 uses=1，次卡 1~1000，时间卡 uses=null，days=激活后有效天数 1~3650，首次须在购买后30天内激活。价格 1~999999。
- 岩友 POST /api/pay {productId, price, requestId, revision} → {card:Card, replay:boolean}，模拟确认支付，带展示的单价防改价，新购买必须携带展示时的 revision 防同价改权益。每次新购买、新核销生成独立 UUID 字符串，重试复用。
- 岩友 GET /api/wallet → {cards:Card[], visits:Visit[]} 新的在前。
- 商家 GET /api/merchant/{shopId}/members?q= → Member[]，按本主体分页，默认 50，size 上限 100。`by=ANY` 为空时列出全部，数字同时查会员和卡号，文字按姓名子串查找。`by=NAME` 可查数字姓名，`MEMBER`、`CARD` 仅接受 1 至 18 位正整数。仅返回匹配摘要。多位命中时须先人工确认。前台对命中卡号优先精确取卡，也可切到全部票卡。
- 商家 GET `/api/merchant/{shopId}/members/{id}` → `{id,name,joinedAt}`。每次读取都重新核实当前主体。查看不授予核销权。
- 在会员详情路径后添加 `/cards`、`/visits` 或 `/reversals`，分别取得 `Slice<Card>`、全部到店或仅撤销的 `Slice<Visit>`。可传 `size`（默认 20，范围 1–100）、`before`（正整数）和仅限票卡的 `cardId`。
- 商家 POST /api/merchant/{shopId}/verify {cardId,requestId,memberId?,orderId?} → ReceiptView。网页提交全部四项，锁定卡后复查所属会员及订单。remaining 是当前可用次数，时间卡为 null。
- 商家 GET /api/merchant/{shopId}/verify/{requestId} → 同一结构，replay=true。限当前操作者及原店。流水已撤销时仍返回原记录、撤销原因和当前余额。404 可能是原事务尚未提交。仅可用原载荷重试或主动结束。
- 商家 POST `/api/merchant/{shopId}/verify/cancel`，请求体同核销。若原请求先提交，返回真实流水。若主动结束先提交，同编号永远不能再扣减。
- 商家 POST /api/merchant/{shopId}/reverse {visitId,reason} → Visit。只可在原核销店，原因必填 1~200 字。
- 商家 GET /api/merchant/{shopId}/ledger → {sales:number,orderCount:number,visitCount:number,reversalCount:number,validCount:number,orders:Order[],visits:Visit[]}，sales 金额，visitCount 含撤销，validCount 净到店，销售与到店独立。
- 岩友 POST /api/reviews {visitId, discipline:"BOULDER"|"ROPE", level:"V3", tags:["静态平衡","友好"], text:""} → Review。每条有效未评价流水一次。水平 1~16 字，标签 1~5 个每个 1~16 字，评价 0~300 字。
- 公开 GET /api/shops/{shopId}/reviews → {groups:[{discipline,level,samples:number,tags:{"静态平衡":2,"友好":1}}],reviews:Review[]}。仅有效、未隐藏。公开响应脱敏 visitId 为 null。
- 平台 GET /api/platform/reviews → Review[] 全部。POST /api/platform/reviews/{id} {hidden:boolean} → Review。

```ts
type Product={id:number,revision:number,shopId:number,name:string,type:"SINGLE"|"COUNT"|"TIME",price:number,uses:number|null,days:number,shopIds:number[],shopNames:string[],enabled:boolean}
type Card={id:number,orderId:number,memberId:number,shopId:number,shopName:string,name:string,type:"SINGLE"|"COUNT"|"TIME",price:number,uses:number|null,remaining:number|null,days:number,shopIds:number[],shopNames:string[],purchasedAt:string,activatedAt:string|null,activateBy:string,expiresAt:string,status:"UNUSED"|"ACTIVE"|"EXPIRED"|"EXHAUSTED"}
type Member={id:number,name:string,match:"ALL"|"NAME"|"MEMBER"|"CARD"|"BOTH",matchedCardId:number|null}
type Slice<T>={items:T[],next:number|null}
type ReceiptView={status:"SUCCEEDED"|"REVERSED"|"REJECTED"|"CANCELLED",replay:boolean,retry:boolean,visit:Visit|null,remaining:number|null,cardId:number,memberId:number,orderId:number,message:string|null,traceId:string}
type Visit={id:number,shopId:number,shopName:string,cardId:number,memberId:number,name:string,usedAt:string,reversed:boolean,reversedAt:string|null,reason:string|null,reviewed:boolean} // name 卡名
type Order={id:number,memberId:number,cardId:number,shopId:number,name:string,price:number,purchasedAt:string} // name 卡名
type Review={id:number,visitId:number|null,shopId:number,shopName:string,discipline:string,level:string,tags:string[],text:string,hidden:boolean,valid:boolean,createdAt:string}
```

演示 1 甲单次票88（可在甲乙使用）、2 甲次卡 368元5次（甲乙）、3 甲时间卡（仅甲）、4 乙单次票98、5 乙次卡（仅乙）、6 丙单次、7 丁单次。101 初始有乙次卡。

## 商品编辑和购买

商品编辑先用 `lockOfferForEdit` 锁定销售店的商品，普通购买用 `ordinary` 锁定可见商品。缺失版本返回 400，旧版本返回 409，页面引导重新核对，即使价格完全相同也适用。不能为了兼容旧客户端就替它补取最新版本。版本变化后，商家明确放弃本次修改才能载入最新方案。消费者重新查看最新权益后还须再次确认。

成功订单按买家与请求编号优先重放。重放仍核对商品、价格和活动类型，允许旧版客户端缺省版本，避免因商品变更、停售或治理而丢失凭证。返回原订单对应的卡及其当前余额。名称、期限、次数和门店范围来自成交快照。商品售出只增加销量，不会让其他买家已确认的同一版本失效。

## 核销、主动结束和撤销

| 观察结果 | 核销 POST | 查询 GET | 主动结束 POST |
|---|---|---|---|
| 暂未确认 | 网络中断或超时应保留原号 | 404，可能尚在等锁 | 取得同一行锁后再作裁决 |
| `REJECTED` | 409，余额或有效期拒绝 | 200，返回最近的拒绝原因 | 200，转入 `CANCELLED` |
| `CANCELLED` | 409，永久拒绝该编号 | 200，返回已取消 | 200，重放取消结果 |
| `SUCCEEDED` | 200，带原流水 | 200 | 200，带真实流水 |
| `REVERSED` | 200，带已撤销的原流水 | 200 | 200，带已撤销的原流水 |

上述结果均假定授权与载荷校验通过。操作员越权、跨主体、会员或订单与卡不匹配等直接返回错误，不创建业务决议。`replay` 表示只查询或重放已有决议，`retry` 表示前次拒绝后再次尝试扣减。对于已提交的拒绝，前台仍可在余额恢复后按原号重试。已结束和已撤销的请求都无法重新扣减。只有存在有效流水，才能由原店发起带原因的撤销。

```mermaid
stateDiagram-v2
  [*] --> 未确认
  未确认 --> 已拒绝: 余额或有效期拒绝
  未确认 --> 已取消: 结束先取得卡行锁
  未确认 --> 已核销: 核销先提交
  已拒绝 --> 已核销: 同号重试满足条件
  已拒绝 --> 已拒绝: 同号重试仍不满足
  已拒绝 --> 已取消: 主动结束
  已核销 --> 已核销: 重试或主动结束返回原流水
  已核销 --> 已撤销: 原店纠错
  已取消 --> [*]
  已撤销 --> [*]
```

在 `CommerceRedeem.decide` 的 `lockCard` 后设断点。核销、取消、撤销共用卡行互斥。读写隔离级别为 READ COMMITTED，等待锁后重新读已提交的决议。查询在 REPEATABLE READ 快照里拼装当前余额、流水和撤销原因。核销事务先写决议和审计，再由事务外的控制器映射 409，避免抛出运行时异常把拒绝记录也回滚。真正的数据冲突或数据库异常仍回滚整个事务。

`redemption_attempts` 保留与 V3 一致的两条唯一约束，分别覆盖操作员与请求号、卡号与请求号。会员和订单由不可变的卡归属决定。若不同卡并发抢用同一操作员的同一编号，数据库唯一约束使后写者整笔回滚。撤销仅追加到 `reversals` 并重算余额、激活时间及评价资格，不改写原流水。前台仅在当前标签页的 `sessionStorage` 保存未决编号和不可变标识，清空存储或关闭标签页后需凭操作流水核对。

## 会员分页与升级

会员目录的 `page` 和 `size` 适合浅页与按页返回。目录按会员编号倒序，插入新会员可能令跨页出现重复。查卡号时只多做一次精确归属查询，返回 `matchedCardId`。会员和卡号分别命中两个人时返回两行，同一人双重命中时 `match=BOTH`。

历史列表每次读取至多 `size+1` 条，响应截到 `size`，将最后一条的排序键放在 `next`，下一页原样传给 `before`。票卡按订单编号倒序，到店和撤销按原流水编号倒序，`next=null` 表示已到末尾。前端保留当前浏览路径的游标，回翻时重新取数。并发新增不会把原页末条挤入下一页，已浏览的历史若发生撤销应刷新查看。列表没有跨请求不变快照，也没有对每一页执行历史总数统计。批量查范围限定在本页卡号，避免逐卡访问数据库。

V14.1 回填旧核销决议，V14.4 在 `visits` 上回填历史会员编号，并建立 `(member_id,id)`。核销写入值取自锁定卡关联的订单，查询同时校验订单归属。仅看撤销时，若撤销极少，仍可能检查多条流水才能填满一页。索引减少排序代价，同时增加核销写放大和迁移时间。两个迁移都需**先停止 V1 写入并排空事务**。新列虽为 INVISIBLE，仍须显式写入且非空，不能直接回滚到 V1 写入器。升级前备份，演练恢复后再切换。

可从 `CheckoutIT`、`tests/desk.py`、`web/desk.e2e.mjs`、`tests/commerce.py` 和 `tests/member_capacity.py` 查看相应断言。旧版“会员搜索结果中包含卡”的测试迁移为“同主体可读指定会员的卡详情且快照相同”，同时断言搜索没有内嵌集合、跨主体详情不可读、查看资格不会自动取得核销权。
