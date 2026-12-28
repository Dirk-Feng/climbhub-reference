# V1.1 可观测性与故障定位

本机轻量入口为平台消息中心、平台权限下两个 JVM 的 /actuator/prometheus 与各进程 JSON 日志。无需 Grafana 也可复核。V1.1 未部署远程采集器、分布式追踪后端或告警推送。监控接口通过 Spring Security 限制为平台身份。浏览器不应长期缓存登录令牌以供采集，切勿归档登录响应、请求体、Authorization 或整个日志目录。

## 从一笔业务开始

1. CAPTURE=1 ./demo test --yes。输出在 .run/实例/acceptance/运行号/evidence/verification。metrics、guide-trace、purchase-trace 和 cross-store-trace 分别留证，全部齐备才额外生成 observed.json、traces.json。脚本 observe.py 在滚动重启前读取两台实例；重启会清空进程内计数。在开发者工具查看响应的 X-Instance、X-Request-Id，只记录这两个字段。
2. 付款按订单号在平台精确查询，核对订单、发卡、销售日、通知、两个事件、各回执节点。浏览器丢响应时，可从订单的 sale_events.trace_id 反向定位 MOCK_PAY 审计。日志 project-sale 表示尝试，projection-committed 才表示提交成功。重放不会再累计。
3. 核销与撤销是不同 HTTP 请求，用 visits.id 与 reversals.visit_id 关联，核销尝试还能定位被拒和被取消的操作。按 audit.trace_id 找同一条 HTTP 日志，确认处理端口和状态。回看卡余额时，已撤销到店必须剔除。
4. 找馆入口的请求号传给 Python Turn.traceId。Python 向 Java 发起只读请求，Java 为子请求另生成编号，日志 linked-read 记录 parentTrace。外部客户端可能伪造该提示，绝不能用于身份认证、幂等或权限判断。原始输入、摘要和授权不进跟踪样本。

## 指标与判断

下表采用 Micrometer 原名，Prometheus 导出把点转成下划线，计时器常带 seconds 后缀，计数器带 total。聚合前区分进程指标和共享数据库指标。

|观察面|入口|排查动作|
|---|---|---|
|HTTP|http.server.requests 直方图、climb.http 与 climb.actions|对 route 模板和状态组统计，分开正常售罄、版本冲突、限流和系统错误|
|JVM|jvm.memory.used、jvm.gc.pause、jvm.threads.live、process.cpu.usage|先看 CPU 配额、GC 和同机任务，再解释尾延迟|
|连接与 SQL|hikaricp.connections.active、pending、acquire，climb.mybatis|Mapper 时间含映射，不覆盖 JdbcClient；结合 performance_schema 的摘要和 EXPLAIN ANALYZE|
|缓存|climb.cache、climb.cache.wait、climb.venue.queries|区分 hit、miss、shared、coalesced、fill、bypass。等待期间读事务仍可能持有连接|
|交易|climbhub.promotion.requests、climb.purchase.deadlock.retry、climbhub.redemption.requests|HTTP 成功可能是重放。订单吞吐按去重订单行，核销净数扣除撤销|
|投递|climb.events.claim、send、backlog、ignored、send.errors、consume.lag、duplicate、dead|积压为每 15 秒采样的全局状态，双节点取最大值，不能相加。dead 计数表示进入次数，当前死信数量看 backlog|
|查询与助手|climb.board.read、partial、rejected、climb.guide.turn、degraded|看汇总超时、拒绝和未完成流，不能只查 HTTP 200|

以下表达式需要接入兼容的 Prometheus。示例窗口 5 分钟，阈值应由目标流量和恢复预算决定。不要把路径里的订单号、会员号、追踪号作为标签。

```promql
histogram_quantile(0.95, sum by (le,uri) (rate(http_server_requests_seconds_bucket[5m])))
max by (state) (climb_events_backlog{state=~"PENDING|SENT|DEAD"})
sum by (reason) (increase(climb_events_ignored_total[5m]))
max_over_time(hikaricp_connections_pending[5m])
```

死信非零先按状态、订单或类型定位，确认原订单和回执，修正错误后重放。发现 REPORT 已有回执但日报不符时按店、业务日期先核对，再执行重建。积压递增且回执停滞时先确认消费者分配、数据库连接与 Broker 健康；不能盲目重发全部订单。故障恢复后重新运行 tests/reconcile.py 对应的全量核对（由 demo 的 test、perf、faults、soak 入口自动执行）。

## 从 267463d 干净克隆截取的三条链路

以下是相同一轮数据，编号只用于本次核对，重建后会复用。[浏览器记录](evidence/v1.1/browser/browser.json) · [关联结果](evidence/v1.1/traces/traces.json) · [数据库联查](evidence/v1.1/traces/facts.txt) · [两个节点的指标摘录](evidence/v1.1/traces/observed.json)。

| 入口 | 追踪前缀与实例 | 最后应该看到什么 |
|---|---|---|
| 消费者 POST /api/pay | 19840f68，19740 返回 200 | 审计 71，订单 3 和卡 3，门店范围 5、6，一条通知。NOTICE 4 和 REPORT 5 均为 DONE，两个回执由 19740 提交 |
| 销售店 1 发卡，在门店 2 核销和撤销 | 4ddb8f85 与 853dfc76，19740 分别返回 200 | 卡 17 的到店 21 关联门店 2，另有门店 1 的到店 20。两条都找到撤销，余额 1。两个 HTTP 调用通过到店号关联 |
| Java 到 Python 再回查 Java | 主请求 78d342f5，19740 | Python 记录 3 次 HTTP。子请求 5ef33acd 由 19740 处理，612938cf 与 5ef56ab8 由 19744 处理，三个 parentTrace 一致且均为 200 |

HTTP 200 只能确认请求处理结果。观察回执时要核对事件种类、提交状态与业务表。积压 gauge 在数据库已排空后可能还保留上次采样值，重启也会清空本地计数。单次观察不能计算窗口趋势。这里用了应用追踪号和手工关联，未实现 W3C span 树。

### 入口拥堵排查

先按双 JVM 分别查看 `climb.purchase.entry.wait` 的累计等待时间与次数、`climb.purchase.busy{stage=entry}` 和 `climb.http.auth.busy`。再对照 Hikari 的 active、pending、timeout 和交易计数。前置过滤器发生的 429 或会话库不可用的 503 不会进入 `CommerceAdmission.buy`。使用 `climb.actions` 汇总客户端结果，不能把两层计数相加。数据库繁忙或传输中断后先按原编号查结果，禁止换号自动重付。

## V1.1.1 的请求关联

[客户端](tests/http_sample.py) 生成随机 UUID，在解析正文前记录真实状态、实例、首部时刻和字节数。无响应头时 HTTP 为 0，无法归属节点时 instance 为 0。先看 result，再看 error 和 unknown。空 503 可以同时是 unavailable、EmptyBody 和交易结果待查。售罄、限购、明确拒绝、限流、重放、助手降级各自统计。原始交易编号留在业务层，实验编号不能用来重放交易。

在独立 LAB 栈，带格式合法 X-Lab-Id 的请求由 [BearerFilter](src/main/java/hub/security/AccessPolicy.java) 打开 [Diagnostics](src/main/java/hub/Diagnostics.java) 的线程局部范围。Spring 在写响应前返回 Server-Timing。耗时至少 250 ms 或记录到活动锁查询的请求，在 finally 清理范围并另记 lab-sample。序列化、响应写入与线程恢复都可能发生在 prepared 之后。事务监听器的 begin 含初始化，tx 包含其中的 SQL，commit 也在事务时间内。客户端读取、Caddy 上游耗时、应用线程与 SQL 的时间区间相互重叠。

[实验遥测](experiments/telemetry.py) 将单调耗时和 Unix 微秒时刻分开保存。操作系统每秒采样，资源探测完成后再等十秒。连续两个样本间仍可能发生短暂饱和。参见[原始记录与统计方法](evidence/v1.1.1/README.md)及[长请求时间线](STABILITY_REPORT.md)。
