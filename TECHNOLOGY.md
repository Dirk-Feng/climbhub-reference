# ClimbHub 技术栈与复核入口

本地单机、双应用实例，虚构业务。具体版本由 [pom.xml](pom.xml)、[Compose](compose.yaml)、[Python 依赖](assistant/requirements.txt)、[前端锁文件](web/package-lock.json) 与 [Caddy 安装器](infra/caddy.py) 确定。Java 路径相对 src/main/java/hub，Python 运行时路径相对 assistant/runtime。

| 技术 | 实际位置与所解决的问题 | 验证入口 |
|---|---|---|
| Java 21、Spring Boot 4、Spring MVC | Reference 和 CommerceApi 将 HTTP 参数绑定到 record，统一返回业务状态与请求标识 | CommerceTest、SecurityIT、CheckoutIT |
| Spring Security、BCrypt | security/AccessPolicy 识别 Bearer，SessionDirectory 复核账号状态，Identity 核验密码 | SecurityIT、tests/governance.py、experiments/coherence.py |
| MyBatis、JdbcClient | CommerceStore 映射订单、核销与快照，EventStore 处理领取、回执和投影 | tests/commerce.py、tests/market.py、tests/reconcile.py |
| MySQL 8.4、InnoDB、Flyway | V3 会员与卡，V8 库存，V10 事件，V11 配额，V13 排序，V14 投递时间。行锁与唯一约束保证重复提交安全 | CheckoutIT 的 V6 升级和提交前取消、SecurityIT 空库、[执行计划](evidence/round3/performance/a.json) |
| HikariCP、JUC | 每节点 16 个连接。CommerceAdmission 用 Semaphore 约束本机抢购并发，Projections 用 ThreadPoolExecutor 和 CompletableFuture 查询事件页，VenueCache 合并同版本读 | tests/flash_benchmark.py、experiments/reads.py、experiments/hotspot.py |
| Redis 7.4、Spring Data Redis | 版本键 MGET 和批量回填，抖动 TTL，故障时回源 | experiments/coherence.py、VenueCacheTest |
| Redisson、Lua | VenueCache 限时跨实例锁。CommerceAdmission 单脚本 INCR 和 PEXPIRE，超限仍可重放已提交订单 | [过期突发](evidence/round3/performance/hotspot-after.json)、tests/market.py 的 rate_limiter |
| Apache Kafka 3.9.1、Spring Kafka | KafkaDelivery 两个 topic、两个组。Transactional Outbox、重试、DEAD 与回执唯一键保护日报和通知 | experiments/faults.py、experiments/delivery.py、tests/reconcile.py |
| Actuator、Micrometer、Prometheus | security/AccessPolicy、EventStore、GuideBridge 的请求、回执、工具和运行指标。授权后可抓取 /actuator/prometheus | evidence/verification/observe.py、平台运行监控，无常驻 Prometheus 服务 |
| Python、FastAPI、Uvicorn、Pydantic | assistant/__main__.py、api.py、schema.py 校验请求和流式响应 | assistant/test_runtime.py、web/product.e2e.mjs |
| LangGraph、asyncio、HTTPX | harness.py 条件边、工具批次和超时，io.py 只读 Java，tools.py 缩小上下文并复核事实 | evidence/agent/consent.py、context.py、round3.py |
| 原生函数调用、结构化输出 | policy.py、schema.py 中的 Live 与 Proposal，按轮暴露函数与验证模型输出 | 合成协议测试、evidence/agent/live_review.py。真实供应商尚未验证 |
| Vue 3、TypeScript、Vite | web/src/Explore.vue、Desk.vue、Platform.vue 三端导航，agent/stream.ts 消费 NDJSON，workspace/redemption.ts 恢复核销 | npm run build、web/e2e.mjs、web/product.e2e.mjs、tests/desk.py |
| Caddy、Docker Compose | infra/Caddyfile 代理两实例和流式响应，Compose 负责本地中间件与专用卷 | ./demo status、experiments/faults.py、tests/persistence.py |
| Maven、JUnit Jupiter、MockMvc、Testcontainers | pom.xml、src/test/java/hub，真实 MySQL 测试与单元测试分开运行 | mvn test、mvn -Dtest=SecurityIT,CheckoutIT test |
| Playwright、Chromium、Jenkinsfile | 真实浏览器请求、桌面和移动视口，流水线编排本地命令 | CAPTURE=1 ./demo test --yes。远程 Jenkins 与真机未验证 |

## 一次调试只跟一个标识

1. 购买从浏览器订单请求的 requestId 开始。用 consumer_id 与 request_id 找到 orders.id，再由 cards.order_id、sale_events.order_id 分别看同步和异步结果。
2. 到店从卡号、操作员和核销 requestId 开始。按 visits.id 连接 reversals 和 reviews。不要用购买请求号代替核销请求号。
3. 助手从单轮 trace 的工具名、批次、实例和确认依据开始。不要将登录 Bearer、临时授权或对话令牌写入调试文档或截图。
