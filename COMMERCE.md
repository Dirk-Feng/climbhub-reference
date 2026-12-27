# 交易接口

分页查询、库存与活动字段参见 [商城增量契约](MARKET.md)。均以 /api 开头，JSON，Bearer token。时间北京时间 ISO 本地时间。金额整元。ID 为数字。**样例中的字符串取值以字段定义为准**。

- 公开 GET /api/shops/{shopId}/products → Product[]，销售店在售产品。商家 GET /api/merchant/{shopId}/products → 全部 Product[] 含停售。
- 商家 POST /api/merchant/{shopId}/products → Product，Body 同 Product，新增省略 id，更新带 id。范围必须含销售店、同主体。单次票 uses=1，次卡 1~1000，时间卡 uses=null，days=激活后有效天数 1~3650，首次须在购买后30天内激活。价格 1~999999。
- 岩友 POST /api/pay {productId, price, requestId, revision?} → {card:Card, replay:boolean}，模拟确认支付，带展示的单价防改价，Web 同时传 revision 防同价改权益。每次新购买、新核销生成独立 UUID 字符串，重试复用。
- 岩友 GET /api/wallet → {cards:Card[], visits:Visit[]} 新的在前。
- 商家 GET /api/merchant/{shopId}/members?q= → Member[]，按本主体分页，默认 50，size 上限 100。`by=ANY` 为空时列出全部，数字同时查会员和卡号，文字按姓名子串查找。`by=NAME` 可查数字姓名，`MEMBER`、`CARD` 仅接受 1 至 18 位正整数。响应包含匹配会员的全部卡，精确卡号模式在桌面只展示目标卡。
- 商家 POST /api/merchant/{shopId}/verify {cardId,requestId,memberId?,orderId?} → {visit:Visit,replay:boolean,remaining:number|null}。网页提交全部四项，锁定卡后复查所属会员及订单。remaining 是当前可用次数，时间卡为 null。
- 商家 GET /api/merchant/{shopId}/verify/{requestId} → 同一结构，replay=true。限当前操作者及原店。流水已撤销时仍返回原记录、撤销原因和当前余额。404 可能是原事务尚未提交。只可原号重试，不自动生成新确认。
- 商家 POST /api/merchant/{shopId}/reverse {visitId,reason} → Visit。只可在原核销店，原因必填 1~200 字。
- 商家 GET /api/merchant/{shopId}/ledger → {sales:number,orderCount:number,visitCount:number,reversalCount:number,validCount:number,orders:Order[],visits:Visit[]}，sales 金额，visitCount 含撤销，validCount 净到店，销售与到店独立。
- 岩友 POST /api/reviews {visitId, discipline:"BOULDER"|"ROPE", level:"V3", tags:["静态平衡","友好"], text:""} → Review。每条有效未评价流水一次。水平 1~16 字，标签 1~5 个每个 1~16 字，评价 0~300 字。
- 公开 GET /api/shops/{shopId}/reviews → {groups:[{discipline,level,samples:number,tags:{"静态平衡":2,"友好":1}}],reviews:Review[]}。仅有效、未隐藏。公开响应脱敏 visitId 为 null。
- 平台 GET /api/platform/reviews → Review[] 全部。POST /api/platform/reviews/{id} {hidden:boolean} → Review。

```ts
type Product={id:number,revision:number,shopId:number,name:string,type:"SINGLE"|"COUNT"|"TIME",price:number,uses:number|null,days:number,shopIds:number[],shopNames:string[],enabled:boolean}
type Card={id:number,orderId:number,memberId:number,shopId:number,shopName:string,name:string,type:"SINGLE"|"COUNT"|"TIME",price:number,uses:number|null,remaining:number|null,days:number,shopIds:number[],shopNames:string[],purchasedAt:string,activatedAt:string|null,activateBy:string,expiresAt:string,status:"UNUSED"|"ACTIVE"|"EXPIRED"|"EXHAUSTED"}
type Member={id:number,name:string,cards:Card[],visits:Visit[]}
type Visit={id:number,shopId:number,shopName:string,cardId:number,memberId:number,name:string,usedAt:string,reversed:boolean,reversedAt:string|null,reason:string|null,reviewed:boolean} // name 卡名
type Order={id:number,memberId:number,cardId:number,shopId:number,name:string,price:number,purchasedAt:string} // name 卡名
type Review={id:number,visitId:number|null,shopId:number,shopName:string,discipline:string,level:string,tags:string[],text:string,hidden:boolean,valid:boolean,createdAt:string}
```

演示 1 甲单次票88（可在甲乙使用）、2 甲次卡 368元5次（甲乙）、3 甲时间卡（仅甲）、4 乙单次票98、5 乙次卡（仅乙）、6 丙单次、7 丁单次。101 初始有乙次卡。
