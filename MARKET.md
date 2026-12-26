# 商城、活动、经营分析 API

保留 [原交易接口](COMMERCE.md)。以下相对路径统一加 /api，GET 为默认动词。日期为北京时间 ISO 本地时间，金额为整元。分页参数 page 从 1 开始，size 默认 20，最大 100。所有写请求均在服务端校验登录、角色和归属。库存单位为张。

```ts
type Page<T>={items:T[],page:number,size:number,total:number}
type Item=Product & {shopName:string,hidden:boolean,stock:number|null,sold:number,remaining:number|null}
// 旧 Product 上增加以上字段。stock 普通总配额，null 不限，remaining 为剩余。
type Campaign={id:number,revision:number,productId:number,product:Item,shopId:number,title:string,price:number,start:string,end:string,stock:number,sold:number,remaining:number,limitPerUser:number,enabled:boolean,hidden:boolean,status:"UPCOMING"|"LIVE"|"SOLD_OUT"|"ENDED"|"DISABLED",revenue:number}
type TicketOrder=Order & {shopName:string,type:string,productId:number,campaignId:number|null,campaignTitle:string|null,status:"PAID"}
type Report={sales:number,orderCount:number,visitCount:number,reversalCount:number,validCount:number,trend:{date:string,sales:number,orders:number,visits:number}[],exceptions:{id:number,shopName:string,kind:string,detail:string,at:string}[]}
```

## 消费者和公开接口

- /public/products?shopId=&type=&page=&size= → Page<Item>，/public/products/{id} → Item。售罄但仍在架产品可见，普通购买 /pay 使用原接口。
- /public/campaigns?shopId=&page=&size= → Page<Campaign>；/public/campaigns/{id} → Campaign。详情内嵌 product，商品普通配额与活动专属配额相互独立，活动沿用商品权益。活动时间 [start,end)，固定演示时钟不走动。1 号活动为甲店进行中活动。2 号乙店预告。
- 登录岩友 /campaigns/{id}/eligibility → {eligible:boolean,status:string,bought:number,limitPerUser:number}，status 同 Campaign，已达限购为 LIMIT_REACHED。
- 登录岩友 POST /campaigns/{id}/buy {productId,price,revision,productRevision,requestId} → {card:Card,replay:boolean}，revision 为活动版本，productRevision 为内嵌 product.revision，price 为活动价。确认模拟支付同步发卡。按钮提交期间显示处理中，超时请保留请求编号重试。失败返回 HTTP 409 + message 或可重试 429。
- 登录岩友 /orders?page=&size= → Page<TicketOrder>，/orders/{id} 或 /orders/request/{requestId} → {order:TicketOrder,card:Card}，仅本人，404 表示暂无成功记录。
- /wallet 新增可选 page,size，默认最近 50 张/条，返回增加 cardCount 与 visitCount。

## 商家

- /merchant/{shop}/products 仍返回数组 Item[]。维护产品时无需回传新增字段，库存单独设置。POST /merchant/{shop}/products/{id}/stock {stock:number|null,revision:number} → Item。库存为普通总配额，不低于已售。
- /merchant/{shop}/campaigns → Campaign[]。POST 同路径 {id?,revision?,productId,title,price,start,end,stock,limitPerUser,enabled} → Campaign。新建不传 id；编辑必须传 id,revision。活动总库存 1~1000000，限购 1~20；活动价不高于原价。已有订单后 productId、价格、开始时间和限购不可改，剩余可调整，stock 不低于已售。
- /merchant/{shop}/ledger?orderPage=&visitPage=&size= 原结构，明细按页返回（默认 20），订单增加 TicketOrder 字段，总计按全部记录计算。/merchant/{shop}/members?q=&page=&size= 原数组结构，默认 50。
- /merchant/{shop}/analytics → Report。统计累计，trend 最近 7 个自然日，exceptions 包含近期撤销、低库存等记录。

## 平台

- /platform/products?shopId=&page=&size= → Page<Item>，/platform/campaigns?shopId=&page=&size= → Page<Campaign>。含停售和被隐藏。POST /platform/products/{id} 和 /platform/campaigns/{id} {hidden:boolean,reason:string} → {ok:true}，原因必填。
- /platform/orders?shopId=&orderId=&page=&size= → Page<TicketOrder>，/platform/analytics → Report。
