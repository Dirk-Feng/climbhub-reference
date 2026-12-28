# 找馆助手的跨语言时限和故障恢复

## V1.1.2 复查一次取消和一个 HTTP 200

在 [core9 的 Python 记录](evidence/v1.1.1/core9/guide.jsonl.gz)和 [Java 记录](evidence/v1.1.1/core9/http.jsonl.gz)中，按 `f4caff06-d410-426f-a4b4-78196aae6f20` 匹配 Python 的 id、Java 的 traceId 和子读的 parentTrace。

| 位置 | 当次观测 |
|---|---|
| 31744 的时钟 | Python 12.23 ms 收到首部，12.79 ms 读完 |
| 找馆列表 | 单次预算 2,000 ms，3,140.02 ms 记录 cancelled，未观察到响应首部 |
| Python | find_gyms 在 3,140.32 ms 报 timeout，整轮 3,180.33 ms，预算 9,000 ms，未重试 |
| 31740 的聊天流 | 4,496.83 ms，HTTP 200。22:02:30.216752 完成记录 |
| 31740 的另一条关联读 | HTTP 200，22:02:30.230924 记录，比聊天入口晚约 14 ms |

当时工具的 3 秒和读取的 2 秒均已过，继续重试没有预算。子任务结束与记录取消之间可能有调度和资源回收开销。原关联日志缺少路由、尝试编号和耗时，无法将末条记录的 200 直接当成 Python 读到的响应，亦无法用 3,140 ms 推算 SQL 用时。进度帧可先提交 HTTP 200，完整终帧仍可能是超时降级。浏览器在[这次验收](evidence/v1.1.1/logs/core9.log#L686)没有取得可用推荐。

### V1.1.2 的时钟与读取边界

- [Java 桥接](src/main/java/hub/GuideBridge.java)从本机 Timebox 生成 `X-Guide-Now`，沿用冻结时间或上海本地时间，ISO 本地日期时间不带偏移。外部请求头不会透传。每轮使用同一时间解释“今天”等条件。旧桥接和独立命令行缺少该头时仍 GET 时钟。新桥接省去一次可能延迟的 GET，仍经网关读实时列表、按原规则截断 25 家并复核候选。授权查卡、跨轮撤权与记忆版本校验不变。
- Java 保留相对预算，另传 `X-Guide-Deadline-Ms`。它使用本机真实 Unix 毫秒，与冻结的业务日期无关。[Python](assistant/runtime/harness.py)开始执行时取绝对截止点剩余、相对预算、离线 9 秒或外部模式 25 秒上限的最小值。若已过期，不进入图、不发起读。进程内继续用单调时钟，同机传输和排队会扣减 Java 剩余预算。跨主机部署需重新评估时钟误差。
- [读取与重试](assistant/runtime/io.py)使用同一工具的截止点，子任务继承该点，退避和排队计入 3 秒。GET 至多 2 秒，其中等连接池至多 250 ms，本机建连至多 500 ms。首部、正文、工具和整轮返回时再次检查，防止事件循环延迟执行定时器时接纳迟到结果。池满、建连超时、已读部分正文后断开、HTTP 408 均不重读。网关 502/503/504 或首部前的暂时传输故障至多重试一次。公开读超时仍受每轮一次、限定路由及未收首部约束。重试前至少需剩 350 ms，退避 40 ms 完成后不足 310 ms 就放弃。严格拒收迟到结果可能使旧版本表面成功的请求计为失败。
- 子读取携带随机 `X-Guide-Read-Id`、父编号和 `X-Guide-Read-Until-Ms`。[Java](src/main/java/hub/GuideReadDeadline.java)只把这些不可信头用作缩短本次 GET 的提示。限显式接入的路径，父编号、读编号和时间都需符合格式，未来超过 2 秒忽略。不能借此授权、更改其他请求或扩大预算。[公开列表和 summary](src/main/java/hub/Explore.java)在入事务、开始 SQL、批次返回、计算排班时检查，过期返回 408。查卡先验证短期凭据，再检查是否继续查询权益。没有提示的普通调用保持原行为。已经进行的 JDBC、网络写入和其他未接入的只读接口可能继续执行到返回或自身超时。
- `climb.guide.outcome` 按 result 统计进入桥接后的业务结果，分别保留 ok、clarify、denied、timeout 等类别。对照 HTTP 和客户端收到的终帧分析，桥接完成不能证明终帧已送达。Python 每次尝试有独立 readId，可关联 Java 的 linked-read 路由与耗时，即使 Python 尚未读到首部。phase 记录最后观测到的传输阶段，pending 表示无进一步事件。overrunMs 是结束时超出本次预算的时长。整轮因断流取消时仅记录编号、策略、状态和时长，不能据此推断所有关联读都已结束。

### 开销、隔离与复查

启动器已有双节点实际时段、列表、单店摘要和网关只读就绪检查，保留首轮冷启动失败。它不执行冻结题、发放授权或预生成答案。入口每 JVM 6 个席位、Python 合计 12 个、HTTPX 最多 24 条连接。等待 Python 不持有 begin 事务，满席位在新授权之前拒绝。减少一次读取和及时放弃过期工作可减少无效请求，仍共享宿主 CPU、Servlet 线程和 MySQL 连接池。没有由此推出交易尾延迟或混合负载已达标。

- `CLIMBHUB_MODEL_MODE=offline python -m unittest discover -s assistant`。新增[离线测试](assistant/test_read_deadline.py)对照新旧时钟，同一合成问题保留相同答案、候选和条件，子读由 3 次变为 2 次。用受控时钟模拟 3,140 ms 后才收到完整正文，验证 1,140 ms 超额、清理、拒收及不重放。该场景用于验证保护逻辑，与历史未观察到首部的情形分开。
- `mvn -Dtest=GuideBridgeTest,GuideReadDeadlineTest test`。[桥接测试](src/test/java/hub/GuideBridgeTest.java)使用本地 HTTP 替身检查双时钟、业务指标、断流、凭据和后续复用。[读取测试](src/test/java/hub/GuideReadDeadlineTest.java)检查过期前置拒绝、SQL 前二次检查、无效提示和线程复用。真实验收另看本轮交付记录。

---

## V1.1.1 历史调查

以下运行成本、时限传递方式、命令及结果均保留当时的实现和环境。V1.1.2 的差异见上文。

## 为什么会看到 HTTP 200 和“未能核实”同时出现

V1.1 保留了两种失败信号。Java 没拿到合法的完整结果时，未提交响应通常是 503，已经开始发送的流使用 error 事件。Python 在截止时间内返回了结构完整的降级答案时，HTTP 可以是 200，业务状态仍为 `trace.status=timeout` 或其他失败值。性能统计必须读取后者。

在 [上一版完整命令](evidence/v1.1/logs/finalcore.log#L354) 中，首次 smoke 的时钟查询 242.04 ms，第一次 `find_gyms` 用时 2,026.39 ms，未重试，整轮 2,404.91 ms。此时只收到时钟读取的关联编号。能定位到第一批查询超过了 Python 的单次读取时限，缺少该次请求的首部、连接等待和 SQL 明细，无法单独认定数据库或冷机编译哪个占主导。smoke 运行在新的命令行 Python 进程中，经过网关调用只读 Java 接口，和浏览器通过桥接发问覆盖的组件不同。

[旧 900 秒原始样本](evidence/v1.1/performance/soak.json.gz) 的 `rawFields` 只包含路径类型、状态、入口节点和客户端耗时。597 次助手请求里，21740 有 303 次成功，21744 有 287 次成功、6 次业务超时，另有 1 次网关错误。预热后的爬升阶段有两次超时，耗时 4,343.530 和 8,223.959 ms。稳定阶段四次分别为 6,166.160、20,263.439、6,535.455 和 4,581.650 ms。六次入口均为第二个 JVM，子请求会再次经网关分发，不能由入口推断哪个 JVM 或哪条 SQL 慢。旧样本缺少逐次 Python 读取和调度记录，只能把这六次定位到业务时限触发，不能将它们全部归因于与 smoke 相同的步骤。

[原验收记录](V1_1_ACCEPTANCE.md#8b05f71-分段复测与间歇性超时) 还保留了两种策略三次 116 题的原始结果。首轮 dynamic 115，full 116。第二轮 dynamic 116，full 115。第三轮两者才都为 116。按轮保留结果，冻结题、预期行为、评分和工具上限均未改动。

## 一次找馆怎样占用资源

```mermaid
sequenceDiagram
    participant B as 浏览器与 Vite
    participant G as Caddy
    participant J as 入口 Java
    participant P as Python
    participant R as 只读 Java 实例
    participant D as MySQL 与 Redis
    B->>G: POST /api/chat/stream
    G->>J: 选择一个入口
    J->>D: 核验会话，递增版本，按授权发短期读凭据
    D-->>J: 事务提交并归还数据库连接
    J->>P: NDJSON，剩余毫秒、必要摘要、临时读凭据
    loop 有界工具批次
        P->>G: 白名单 GET，父请求编号
        G->>R: 重新选路
        R->>D: 公开范围、排班、价目或本人次卡
        D-->>R: 读快照
        R-->>G: 子请求编号、实例、事实
        G-->>P: 有界响应
    end
    P-->>J: 完整终帧与流结束
    J->>D: 校验版本和身份，按结果提交或保持摘要，释放临时授权
    J-->>G: 返回结果或错误
    G-->>B: 流式显示
```

每个 JVM 的 [GuideBridge](src/main/java/hub/GuideBridge.java) 仍只允许 6 个同时问答。等待 Python 的入口占用 Servlet 工作线程，连接数和计算资源与普通请求共享。[GuideAccess](src/main/java/hub/GuideAccess.java) 在调用 Python 前完成 begin 事务，等待期间没有持有该事务的数据连接。两台 Java 共用 Python 的 12 个席位。Python 复用 FastAPI lifespan 内的 HTTPX 客户端，连接及空闲连接上限均为 24，不跟随重定向、不使用环境代理。较大的并行工具批次仍可能排队，连接池等待计入 GET 预算。

助手拿不到会话的写凭证。公开事实不带授权头，只有 `guide/cards` 可携带当轮短期凭据且只能传入时刻。Java 再次验证登录、对话、主体和凭据有效性。候选保持 25 家加一条探测，确认首选时再读摘要，每次 Java 响应上限 256 KiB，特殊日期和 17 段展示约束不变。跨轮复用的只有工具结构和 HTTP 客户端，排班、卡券、价格和身份判断在当轮重新获取。

## 一层时限不能代替另一层

| 层 | 约束 | 作用 |
|---|---|---|
| [浏览器](web/src/agent/threads.ts) | 聊天 37 s，普通 API 默认 45 s | 聊天显式传入 AbortController，不能用普通 API 默认值推算 |
| [网关](infra/Caddyfile) | 上游拨号 500 ms，响应头 42 s，负载均衡尝试窗口 2 s | 响应头时限在收到首部后结束，不能约束整个流。聊天界面可能先退出 |
| Java 入口 | Python 连接 2 s，默认总预算 30 s，读凭据有效期至多 35 s | 从 begin 前计时。HTTP 请求和取完正文共用剩余额度，另外保留 250 ms 给传输、校验和收尾 |
| [Python 驱动](assistant/runtime/harness.py) | 离线 9 s，已有外部模式上限 25 s | `X-Guide-Budget-Ms` 可缩短计算时间，不能提高本地上限。缺少此头则保持旧客户端语义 |
| [Python 回读](assistant/runtime/io.py) | 工具 3 s，单个 GET 2 s，重试前等待 40 ms | 502/503/504 或传输故障至多重试一次。另对时钟及公开找馆引入严格受限的首部前超时重试。拒绝和业务冲突不重试 |

时限使用各进程的单调时钟，跨进程传递剩余时长，不要求双方时钟起点相同。Java 仍有自己的最终检查，收到响应首部后用可取消的定时任务关闭迟迟不结束的正文。只有完整终帧之后读到 EOF 才允许提交，便于干净的 HTTP/1.1 连接回到池中。取消任务会从定时器队列移除，Spring 生命周期结束时关闭客户端和定时器。

**这些数值不等同于用户必定在指定秒数内收到结果。** CPU 调度、同步 JSON 处理、等待协程清理、Java 数据库收尾和浏览器下行写入可能跨过截止点。Python 超时和 20 秒客户端长尾可以同时成立。诊断时要对照请求开始、Java 入站、读取首部、Python 失败、授权释放和客户端结束，避免将它们相加重复计时。

## 取消、降级和状态

- Python 的 [流式接口](assistant/runtime/api.py) 每次有进度就输出，静默 2 秒时补发进度供下游检测断开。ASGI 2.3 的 disconnect 和 2.4 下的发送异常都会关闭生成器、取消后台任务、等待清理，再归还席位。并行工具中任意请求失败时，同组仍在等待的兄弟任务会收到取消并被回收。原先 `asyncio.gather` 在一项失败时可能留下仍在读取的任务，新增离线测试在旧实现上观察到异常返回时另一项清理尚未完成。
- 前端取消不保证所有下游计算立即停止。断开需经过代理和 Servlet 传播，已经执行的 JDBC 读取可能继续到返回或超时，流完成后才断开也无法回滚已提交的摘要。端到端断开的实测与模拟场景要分开报告。
- 未通过完整性检查或下行进度写入失败时，Java 不应用拟提交摘要。结构完整的技术降级答案保留失败状态、清空推荐，只读校验持久化会话版本和撤权状态，避免把本轮续授权误当成已生效。业务上的正常回答、澄清、拒绝仍使用原有版本条件更新。进入新一轮、退出登录或撤权会使旧凭据失效。
- Java 的 finally 显式删除当轮凭据并归还席位。若数据库本身不可用，删除仍可能失败，剩余保护来自短有效期及每次读卡的检查。Python 停机由 Java 报不可用，直接找馆和交易不依赖 Python。

## 可复测的证据与观测点

开发检查点 `f7d0fba` 使用本项目 Python 3.12 离线环境执行 `python -m unittest discover -s assistant`，54 项通过。新增的 [8 项测试](assistant/test_bridge_stability.py) 使用合成响应、ASGI 断开和受控超时，覆盖并发槽满、清理完成后返还席位、低预算降级、能力凭据脱敏、重试和静态结构隔离。Java 检查点 `a60c281` 的 [GuideBridgeTest](src/test/java/hub/GuideBridgeTest.java) 使用本机 HTTP 替身和模拟会话，检查不完整正文、重复终帧、浏览器进度写入异常、续授权保护及后续健康请求。完整版本是否通过须对照本轮运行 SHA 和整套命令日志。旧版的 [停机实验](evidence/v1.1/performance/assistant-faults.json) 属于 8b05f71，不计作本轮结果。

在新建并已确认归属的专用实例上，使用 `CAPTURE=1 ./demo test --yes` 覆盖两种冻结策略及真实授权链，另用 `./demo faults --yes` 检查停机、断流、六个慢流、拒绝第七个请求、交易主链、恢复与有效凭据数量。两条命令都会重建该实例数据。首次失败与同题复测要分开记录。

| 观察点 | 如何读 |
|---|---|
| `climb.guide.active` 与 `climb.guide.degraded` | 按实例看同时占用数，再按 busy、upstream、tool_timeout、tool_error 分组，成功状态和降级不能合并 |
| `climb.guide.phase` 和 `climb.guide.turn` | 对照 begin、headers、body、complete、release 与整轮耗时。body 包括转发进度的时间，complete 包括技术降级时的会话校验 |
| Python 结构化日志 | 按 id 关联入口，reads 项包含归一化路径、尝试次数、预算、收到的 HTTP 状态及首部耗时、关联编号、节点、总耗时和结果。未收到首部时不会伪造 HTTP 状态。整个回合超时被取消的子任务可显示 cancelled |
| 子请求关联 | 入口 traceId 对应 Python id，子读取返回独立编号。并行读取有重叠，不能相加当作墙钟时长。记录不包含问题正文、查询字符串、原始权限凭据和返回实体 |

## 局部对照与成本

Pydantic 参数结构和列表校验器以前随每轮工具选择重复构造，现于进程启动时编译。每轮仍按授权和当前阶段筛选工具，深复制传给决策实现，避免污染后续请求。代价是一次性的导入成本和常驻少量结构。以下是 Python 3.12 的单线程 CPU 微测，完整六工具结构加 26 个无墙区的合成摘要，每组 50 次，六轮交替。每轮每次调用的微秒数如下。

| 方式 | 六轮样本 | 中位数 μs |
|---|---|---:|
| 每次生成 | 3883.52、11998.27、3539.84、5062.18、4567.56、3148.93 | 4225.54 |
| 预编译并复制 | 2878.80、1123.18、278.98、362.35、177.50、131.15 | 320.67 |

本段只测结构构造和校验，未运行网关、模型、Redis 或数据库。共享主机上方差较大，不据此推断整体 QPS、首次调用稳定性或数据库尾延迟。

在项目根目录启用已有本地 Python 环境，用下面的代码复核。

```python
from statistics import median
from time import thread_time_ns
from assistant.runtime.tools import TOOLS, Venue, _VENUES, definitions
from pydantic import TypeAdapter
rows = [dict(id=i+1, name="样本", city="杭州", status="OPEN", distanceKm=1,
             minPrice=60, facilities=[], walls=[]) for i in range(26)]

def before():
    tools = [{"type":"function", "function":{"name":k, "description":d, "strict":True,
              "parameters":{"required":[], **a.model_json_schema()}}} for k,(a,d) in TOOLS.items()]
    return tools, TypeAdapter(list[Venue]).validate_python(rows)

def after():
    return definitions(TOOLS), _VENUES.validate_python(rows)

assert before() == after()
samples = {"before":[], "after":[]}
for i in range(6):
    for op in ((before,after) if i%2==0 else (after,before)):
        start = thread_time_ns()
        for _ in range(50):
            op()
        samples[op.__name__].append(round((thread_time_ns()-start)/50000, 2))
for k,v in samples.items():
    print(k, v, "median", round(median(v), 2))
```


## 公开读取的短暂超时

在 afc93dc 的干净首跑中，[63 题](evidence/v1.1.1/core3/original.json.gz) 有 9 个策略与用例组合不符合预期。整个助手日志含列表 5、单馆 3、时钟 2 次超时。一次会话中的早期读取失败还会影响后续补充条件。随后不改代码、恢复原有 CPU 分配，在同一实例单独跑 [116 题](evidence/v1.1.1/afc116/round3.json.gz)，两策略都通过。因此仍需分开看冷启动、首次调用和主机争用。

新增保护只适用于未收到响应头的 public/clock、public/shops 和 public/shops/{id}，每轮对话只允许一次超时引发的重读。当前工具剩余不足 350 ms 时直接降级。原读取结束后退避 40 ms，再用相同工具剩余时限和整轮剩余时限中更小的值，每次最多两秒。不会因已收到部分响应、连接池等待超时或个人权益读取超时而触发这个重试。跨进程到期时，事件循环若没有获得调度，仍可能晚于名义时限才记录 timeout。保留每次读取的状态、预算和重试计数，不能将超时后重读成功说成首次成功。

### V1.1.2 模拟对照的计时边界

开发中复现了一次内存 HTTPX 应答超时，见 [未通过的 Python 记录](evidence/v1.1.2/logs/pyunit.log)。没有经过网关或实际 SQL，单店确认在 2010.90 ms 才读到模拟首部，按 2 秒上限拒收。时钟传参与旧 GET 的**内容等值测试**改用确定性模拟，每个内存响应使三个读时钟共同前进 10 ms，另断言两次读取确为 10 ms。它只能证明在相同条件下少一次调用且内容一致。迟到首部、迟到正文、断流和超额预算另有失败路径用例。真实用户时延、离线冻结集和浏览器均继续使用真实时钟，独立判定。
