# ClimbHub V2.2 找馆与训练助手

在仓库根目录运行 `./demo up`，打开[岩友端](http://127.0.0.1:19742/)，进入「助手」。默认使用离线决策、[中文教材](rag/docs)与真实本机 Java 接口，无需密钥。先试示例问题，再追加「必须有停车场」「离我一公里以内」。没有出发点时应追问。查询本人权益需登录并勾选授权。说「不再查询我的次卡」后清空条件也不会自动恢复授权。

## 追踪一轮问答

1. 浏览器将消息发给 Java 的 `POST /api/chat/stream`。[GuideBridge](../src/main/java/hub/GuideBridge.java) 依据版本选择路径，省略版本走 V1，显式 `version: 2` 走 V2。Java 保管登录会话，只转送一轮临时只读凭据。两个版本共用 [FastAPI](runtime/api.py) 的 12 个执行席位和 24 条连接。
2. V1 的 [LangGraph](runtime/harness.py) 读取 26 条摘要，仅对前 25 家排名。V2 的 [Copilot](copilot/runtime.py) 用 [Skills](copilot/skills) 与 [工具策略](copilot/provider.py) 选择证据，再由[规划器](copilot/planner.py) 每日最多读 8 页、每页 25 家，先算可行支付组合再向策略展示最多 8 家。第 8 页恰满时以 Java 的 `X-Has-More` 区分 200 和 201 家。旧来源缺少该头时保守标为未查完。
3. 两版共用[读取边界](runtime/io.py)。本机绝对截止时间、传入相对预算和运行模式上限共同约束整轮。V1 每工具 3 秒，V2 多日批次每工具 8 秒，单次 HTTP 读最多 2 秒。重试沿用剩余时间。Java 的业务时间单独传递。查看 `trace.id` → `reads[].readId` → Java 子读日志。响应仅保留末 24 条读取明细，完整尝试记录在助手本地日志。
4. 工具失败时，独立的 `recovery` 只传用户明确约束，Java 再按白名单过滤。下轮按条件重新查价、排班和权益。偏好城市等长期默认值在每轮合并，不赋予读卡权。已中断或没有完整终帧的一轮不能保证保存本轮编辑。

## 验证

在仓库根目录用统一入口。下列历史数据集均用于回归，不能再次视为独立留出验证。

| 命令 | 用途 |
| --- | --- |
| `./demo rag-build --rebuild` | 用教材重建索引 |
| `./demo rag-eval --lexical --split all` | 按标题、固定窗口两种分段比较 BM25 与词法改写 |
| `./demo agent-eval --strategy dynamic --split all` | V2 冻结题。需要初始 Java 场馆，票夹和变更事件由评测器模拟 |
| `./demo agent-eval21` | V2.1 冻结 64 个会话，业务和票夹均为合成快照 |
| `./demo mcp-test` | 使用运行中的 Java，对比公开查馆、日历、知识的直接调用与 stdio 工具，拒绝私人工具 |
| `./demo eval --yes` | **清空并重建本项目专用演示卷**，按上述验证流程生成离线回归、原评测与 116 个场景的[对照结果](../AGENT_DESIGN.md#冻结的-116-个场景)，输出在实例内的 `.run/` |
| `./demo live` | 有独立凭据并取得调用授权后，才可运行的公开问题验证，可能计费。见[真实模型验证](../AGENT_DESIGN.md#真实模型的独立验证) |


以下命令在 `./demo up` 准备好的渲染目录内执行，默认用 `cd .run/v22`。自定义实例对应 `.run/$CLIMB_INSTANCE`。脚本在此处使用本实例的端口和虚拟环境。默认 FastAPI 仅在 19741 回环监听，启动器指向 19749 网关，直接在此目录执行 `.run/venv/bin/python -m assistant` 则默认读取 19740 的 Java A。手动启动前请确认对应端口空闲。

| 命令 | 用途 |
| --- | --- |
| `.run/venv/bin/python -m unittest discover -s assistant -v` | 单元、回归与合成协议测试，无需模型密钥 |
| `.run/venv/bin/python -m assistant baseline` | 旧版离线对照，直接读 Java A |
| `.run/venv/bin/python -m assistant smoke` | 用新图与确定性策略查询运行中的 Java，打印结果和轨迹 |
| `.run/venv/bin/python evidence/agent/regression.py` | 外部测试客户端临时变更并恢复商家公告和换线安排，保留审计，输出 [roundtrip.json](../evidence/agent/roundtrip.json) |
| `.run/venv/bin/python evidence/agent/evaluate.py --repeats 1 --output .run/eval.json` | 对比基线、动态与全量工具，验证跨实例身份及会话。可选 1 至 3 次重复 |
| `.run/venv/bin/python -m evidence.agent.round3` | 116 个场景双策略，读回 `.run/round3.json`，同时包含末轮和全程计数。失败时返回非零 |
| `.run/venv/bin/python -m evidence.agent.consent` | 13 轮交替调用两台 Java，检查旧勾选、撤权、重新授权和普通查询 |
| `.run/venv/bin/python -m evidence.agent.context` | 实际 Java 接口与离线策略，检查工具遗漏、摘要损失及历史截断 |

Python 跨服务脚本需要初始演示数据、2026-06-10 10:00 固定北京时间、离线模式和完整双实例部署。先于会改变 user1 权益或商家排期的其他测试执行。合成故障数据仅在单元和协议测试使用。真实模型的对照命令和降额配置见[模型验证](../AGENT_DESIGN.md#真实模型的独立验证)。

V1 代码入口为 [runtime/api.py](runtime/api.py) 和 [runtime/harness.py](runtime/harness.py)。顶层 [guide.py](guide.py) 等模块保留第一轮基线，部分时间解析和展示名称清洗函数由新版复用。
