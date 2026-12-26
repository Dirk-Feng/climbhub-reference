# 本地 HTTP 接口

统一前缀 /api，时间 Asia/Shanghai ISO 2026-06-10T10:00（演示固定），金额整元。直接返回 JSON，不套 envelope，错误 HTTP 4xx/5xx {message}，无返回值的操作 {ok:true}。以下除注明 POST 外均 GET。Authorization: Bearer TOKEN。其他业务见 COMMERCE.md。

## 公开与对话

- /public/clock → {now:"2026-06-10T10:00:00",fixed:true}
- /public/shops?city=杭州&at=2026-06-11T15:00&until=2026-06-11T16:00&lat=30.25&lng=120.16&km=20&facility=淋浴&maxPrice=100&open=true&sport=抱石 （全可选，at 默认 now，until 默认只判断起点，lat/lng 默认杭州中心 30.25,120.16，open=true 要求全时段计划开放，sport 要求有计划可用该类墙区；最多 50 家，按距离升序）→ Shop[]
- /public/shops/{id}?at=...&until=... → Shop
- Shop = {id, name, brand, city, address, lat, lng, facilities:string[], intro, notice, distanceKm:number, status:"OPEN"|"CLOSED"|"UNKNOWN", reason, hours:string[], minPrice:number|null, products:Product[], walls:Wall[]}，hours 当天有效模板时段 ["09:00–22:00"]，minPrice 单次票最低价。Wall={id,name,sport:"抱石"|"难度",style:string,status:"OPEN"|"CLOSED"|"UNKNOWN"|"RESET",reason,lastReset:"2026-06-08T18:00:00"|null}。lastReset 仅计至当前时刻已结束。甲乙各有一面抱石墙，甲刚换，乙较早，均计划开放。甲 id=1 抱石墙 id=1，乙 id=2 抱石墙 id=3，丙丁 id 3,4。甲乙丁品牌「山序」，丙「野径」。甲名 山序 · 云栖馆，乙 山序 · 江湾馆，丙 野径 · 北岸馆，丁 山序 · 远峰馆。
- /public/shops/{id}/calendar?month=2026-06 → [{date:"2026-06-01",hours:string[],status:"OPEN"|"CLOSED"|"UNKNOWN",special:boolean,events:Event[]}]，Event={id,wallId:number|null,start,end,reason}，null 代表全馆闭馆。
- POST /chat {message:string,history:string[] (最近最多 6 条之前的用户消息),consent:boolean} → {answer,shopId:number|null,mode,trace}，consent=true 需 USER，不授权也能提问。Java 向 Python POST /chat 仅传 {message,history,grant?:string}。Python 仅用 grant 访问 /guide/cards?at=... → [{shopIds:number[],remaining:number,expiresAt:string}] 本人有效 COUNT；101 初始只有乙馆次卡；拒绝额外身份参数。

## 会话与治理

- POST /login {username,password} → {token,actor}。演示 user1、user2 只传 username；platform、owner1、owner2、shop1 至 shop4 初始统一 Climb123!。Actor={id,name,role:"OWNER"|"SHOP"|"PLATFORM"|"USER",orgId:number|null,shopId:number|null,mustChange:boolean}。GET /me → Actor。POST /logout {}。POST /password {oldPassword,newPassword} → {ok:true}（8~64 字符，修改后重新登录）。临时凭证强制改密。
- 平台 GET /platform/orgs → Org[]，Org={id,name,active:boolean,ownerId,username,enabled:boolean,shops:Store[]}。enabled 表示负责人登录授权。
- 平台 POST /platform/orgs {name,ownerName,username} → {id,username,password} 一次展示负责人临时凭证。POST /platform/orgs/{id}/state {active:boolean}。停用作废所有凭证及公开状态，恢复后逐级重置。
- 平台 POST /platform/shops {orgId,username,name,brand,city,address,lat,lng} → {id}，门店未授权。POST /platform/shops/{id}/publish {published:boolean}。POST /platform/shops/{id}/profile {name,brand,city,address,lat,lng,facilities:string[],intro,notice} 完整更正。brand 可空，username 4~32 位英数下划线。
- 平台 GET /platform/audit → [{id,actorId,name,action,detail,at}] 最近 100 条。
- 平台重置负责人、负责人授权或重置已任命的店长 POST /accounts/{accountId}/reset {password:操作者当前密码} → {username,password} 一次展示。
- Store={id,orgId,name,brand,city,address,lat,lng,facilities:string[],intro,notice,published:boolean,accountId,username,enabled:boolean,managerId:number|null,managerName:string|null}

## 商家

- GET /manage/shops → Store[]，限本账号管理范围。负责人 GET /manage/staff → [{id,name}]，POST /manage/staff {name} → {id}，POST /manage/shops/{id}/appoint {staffId} 更换店长，需再授权。
- 以下前缀 /manage/shops/{id}。POST /info {facilities:string[],intro,notice}。GET /schedule → {walls:Wall[],rules:Rule[],events:Event[]}。POST /walls {id?,name,sport,style}，不传 id 新增，返回 {id}。
- POST /rules 传 Rule={day:number|null,date:string|null,hours:string[]}，day 周一至日=1~7，date 为特殊日期如 2026-06-11，二选一，hours 如 ["09:00-12:00","14:00-02:00"]，跨日仅限周模板，结束可用 24:00。[] 休息。POST /rules/remove {date:"2026-06-11"} 解除特殊日期。
- POST /events {wallId:number|null,start,end,reason} → {id}，POST /events/{id}/remove {}。时间如 2026-06-11T14:00。

- GET /manage/scope → [{id,name}]，同主体门店，用于选择适用范围。
