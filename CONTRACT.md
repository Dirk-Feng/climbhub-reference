# 本地 HTTP 接口

统一前缀 /api，时间 Asia/Shanghai ISO 2026-06-10T10:00（演示固定），金额整元。直接返回 JSON，不套 envelope，业务错误 HTTP 4xx/5xx {message,traceId}，无返回值的操作 {ok:true}。以下除注明 POST 外均 GET。Authorization: Bearer TOKEN。其他业务见 COMMERCE.md。

## 公开与对话

- /public/clock → {now:"2026-06-10T10:00:00",fixed:true}
- /public/shops?city=杭州&at=2026-06-11T15:00&until=2026-06-11T16:00&lat=30.25&lng=120.16&km=20&facility=淋浴&maxPrice=100&open=true&sport=抱石 （全可选，at 默认 now，until 默认只判断起点，lat/lng 默认杭州中心 30.25,120.16，open=true 要求全时段计划开放，sport 要求有计划可用该类墙区；page 从 1 开始，size 默认 50 上限 100，按原始距离、ID 升序，同一请求最多 7 天，多个设施用英文逗号连接）→ Summary[]。V1.1 保持数组外形。响应头 `X-Has-More` 表示同一快照内是否还有下一条匹配项。动态条件按有效命中计数，跨请求翻页不固定快照。平台建馆、资料更正与查询统一去除城市名末尾的“市”（保留两字地名），沿用城市索引。
- /public/shops/{id}?at=...&until=...&lat=...&lng=... → Shop
- V1.1 的 Summary 是 Shop 去掉 products、intro、notice 后的全部字段。单店附 `summary=true` 也可只取摘要。助手读取前 26 行，第 26 行仅用于标记还有更多，模型候选最多核对最近 25 家并明确截断。Java 每日可录 16 段，前日跨夜延续合并后可再多 1 段，特殊日期会覆盖前日延续。256 KiB 接收保护保留。
- Shop = {id, name, brand, city, address, lat, lng, facilities:string[], intro, notice, distanceKm:number, status:"OPEN"|"CLOSED"|"UNKNOWN", reason, hours:string[], minPrice:number|null, products:Product[], walls:Wall[]}，hours 当天有效模板时段 ["09:00–22:00"]，minPrice 单次票最低价。Wall={id,name,sport:"抱石"|"难度",style:string,status:"OPEN"|"CLOSED"|"UNKNOWN"|"RESET",reason,lastReset:"2026-06-08T18:00:00"|null}。lastReset 仅计至当前时刻已结束。甲乙各有一面抱石墙，甲刚换，乙较早，均计划开放。甲 id=1 抱石墙 id=1，乙 id=2 抱石墙 id=3，丙丁 id 3,4。甲乙丁品牌「山序」，丙「野径」。甲名 山序 · 云栖馆，乙 山序 · 江湾馆，丙 野径 · 北岸馆，丁 山序 · 远峰馆。
- /public/shops/{id}/calendar?month=2026-06 → [{date:"2026-06-01",hours:string[],status:"OPEN"|"CLOSED"|"UNKNOWN",special:boolean,events:Event[]}]，Event={id,wallId:number|null,start,end,reason}，null 代表全馆闭馆。
- POST `/chat` 请求包含 message（最多 500 字）、conversationId（新建时省略）、consent、renewConsent（用户明确重新同意时传 true）和 strategy（dynamic 或 full）。首次兼容之前的 history。返回 answer、shopId、conversationId、mode、trace 与 access（allowed、revoked）。同一对话中，清空条件不会解除撤权。传入登录头须为消费者，读取本人次数卡需逐轮授权。
- POST `/chat/stream` 同样入参，按行返回 NDJSON，按 type 处理进度、result（最终 data）或 error。响应发出后出错仍可能是 HTTP 200，须检查终结帧。POST `/chat/forget` 传 conversationId 清空。并发同一线程后完成的旧轮返回 409。
- Java → Python 内部请求只带问题、受限摘要、策略、可选临时读授权等。Python 用临时 Bearer 访问 `/guide/cards?at=...`，返回本人有效次数卡的 shopIds、remaining、expiresAt。拒绝身份替换、额外参数和常规登录 token。详见 [Agent](AGENT_DESIGN.md)。

## 会话与治理

- POST /login {username,password} → {token,actor}。演示 user1、user2 只传 username；platform、owner1、owner2、shop1 至 shop4 初始统一 Climb123!。Actor={id,name,role:"OWNER"|"SHOP"|"PLATFORM"|"USER",orgId:number|null,shopId:number|null,mustChange:boolean}。GET /me → Actor。POST /logout {}。POST /password {oldPassword,newPassword} → {ok:true}（8~64 字符，修改后重新登录）。临时凭证强制改密。
- 平台 GET /platform/orgs → Org[]，Org={id,name,active:boolean,ownerId,username,enabled:boolean,shops:Store[]}。enabled 表示负责人登录授权。
- 平台 POST /platform/orgs {name,ownerName,username} → {id,username,password} 一次展示负责人临时凭证。POST /platform/orgs/{id}/state {active:boolean}。停用作废所有凭证及公开状态，恢复后逐级重置。
- 平台 POST /platform/shops {orgId,username,name,brand,city,address,lat,lng} → {id}，门店未授权。POST /platform/shops/{id}/publish {published:boolean}。POST /platform/shops/{id}/profile {name,brand,city,address,lat,lng,facilities:string[],intro,notice} 完整更正。brand 可空，username 4~32 位英数下划线。
- 平台 GET /platform/audit → [{id,actorId,name,action,detail,at,traceId}] 最近 100 条。
- 平台重置负责人、负责人授权或重置已任命的店长 POST /accounts/{accountId}/reset {password:操作者当前密码} → {username,password} 一次展示。
- Store={id,orgId,name,brand,city,address,lat,lng,facilities:string[],intro,notice,published:boolean,accountId,username,enabled:boolean,managerId:number|null,managerName:string|null}

## 商家

- GET /manage/shops → Store[]，限本账号管理范围。负责人 GET /manage/staff → [{id,name}]，POST /manage/staff {name} → {id}，POST /manage/shops/{id}/appoint {staffId} 更换店长，需再授权。
- 以下前缀 /manage/shops/{id}。POST /info {facilities:string[],intro,notice}。GET /schedule → {version:number,walls:Wall[],rules:Rule[],events:Event[]}。POST /walls {id?,name,sport,style}，不传 id 新增，返回 {id}。
- V1.1 的 /walls、/rules、/rules/remove、/events、/events/{id}/remove 写入均须加查询参数 `?expectedVersion=表单打开时的version`。缺少版本返回 400，旧版返回 409。重新加载后请核对当前内容和本地输入，再决定是否提交。每次提交都推进整店排班版本。
- POST /rules 传 Rule={day:number|null,date:string|null,hours:string[]}，day 周一至日=1~7，date 为特殊日期如 2026-06-11，二选一，hours 如 ["09:00-12:00","14:00-02:00"]，跨日仅限周模板，结束可用 24:00。[] 休息。POST /rules/remove {date:"2026-06-11"} 解除特殊日期。
- POST /events {wallId:number|null,start,end,reason} → {id}，POST /events/{id}/remove {}。时间如 2026-06-11T14:00。

- GET /manage/scope → [{id,name}]，同主体门店，用于选择适用范围。

## 消息与监控

Spring Security 默认拒绝未列出的入口。每个请求返回 `X-Request-Id` 和 `X-Instance`。401 表示会话失效，403 为权限或强制改密，409 表示业务冲突，429 表示节流。登录失败以小写用户名计数，60 秒窗口最多 8 次尝试，成功后清零。会话 8 小时。

| 方法和路径 | 权限与参数 | 返回 |
|---|---|---|
| GET /health | 公开，访问 MySQL | ok |
| GET /notifications | USER，page 从 1 开始，size 默认 20，最大 100 | 本人 id、orderId、title、body、createdAt、read 数组 |
| POST /notifications/{id}/read | USER，空对象，其他人的消息返回 404 | ok |
| GET /merchant/{shop}/reports | 负责人或本店账号 | 最近 30 个有销售的日期，day、orders、amount |
| GET /platform/accounts | PLATFORM | 身份、作用域、启用状态、改密状态、会话数 |
| GET /platform/events | PLATFORM，parallel 默认 true | pending、sent、failed、delivered，失败优先的 100 条 events，含 id、orderId、traceId、kind、status、attempts、error、createdAt |
| GET /platform/events?orderId=… | PLATFORM，正整数订单号 | 同一快照下本单计数、事件和 order（卡号、店、金额、日期、通知号、该店当日投影），无订单返回空事件和 order=null。历史单允许没有事件 |
| POST /platform/events/{id}/replay | PLATFORM，空对象，仅限 DEAD | ok，重复操作返回 409 |
| GET /platform/metrics | PLATFORM | 当前 instance 的缓存命中、失败旁路、计划查询、消息发送、消费、重复、连接和请求计数 |

交易的分页字段、库存、活动与治理见 [MARKET.md](MARKET.md)。私有数据以服务端主体和身份为准。所有写入示例使用虚构身份。
