# ClimbHub Copilot 的执行与证据

看[一周训练截图](evidence/v2/web/weekly.png)时，可以把用户的问题拆成三件事。“小脚点先练什么”可以查教材。“周五晚上能进哪面墙”要查当天营业和墙区。“能否用同一张卡去三次”还要证明三场共享的资源足够。不同来源的证据在一次请求内汇合。

## 部署和源码

```mermaid
flowchart LR
    UI[Vue 3 会话、改期、引用] --> G[Caddy 18749]
    G --> A[Spring Boot 18740 或 18744]
    A --> DB[(MySQL 会话、权益、排期、偏好)]
    A --> R[Redis 缓存和 Kafka 事件]
    A -->|NDJSON| P[FastAPI 18741]
    P --> L[Copilot 任务与预算]
    L --> C[策略与可选模型]
    L --> T[工具和证据校验]
    T -->|公开查询或单轮凭据| G
    T --> K[(SQLite 教材与向量)]
    T --> S[跨日分配与复核]
    S --> L
    M[独立 MCP 客户端] -->|stdio| X[公开只读服务]
    X --> G
    X --> K
```

| 入口 | 追踪什么 |
|---|---|
| [Chat.vue](web/src/Chat.vue)、[stream.ts](web/src/agent/stream.ts) | 发消息、工具策略和读卡选择。流中只展示已到达的阶段和最终事件。 |
| [GuideBridge](src/main/java/hub/GuideBridge.java)、[GuideAccess](src/main/java/hub/GuideAccess.java) | 校验归属、协议版本、签发与释放授权、按 revision 更新摘要。 |
| [api.py](assistant/runtime/api.py)、[runtime.py](assistant/copilot/runtime.py) | 接收受信内部请求，分解、执行、修复并合成结果。 |
| [state.py](assistant/copilot/state.py)、[constraints.py](assistant/runtime/constraints.py) | 中文时间、次数、硬条件、已确认窗口。 |
| [provider.py](assistant/copilot/provider.py)、[skills.py](assistant/copilot/skills.py) | 组装上下文、生成可见工具集合、选择动作、记录用量和降级。 |
| [tools.py](assistant/runtime/tools.py)、[io.py](assistant/runtime/io.py) | 投影 Java 数据，检查场地、营业、活动与评价。 |
| [planner.py](assistant/copilot/planner.py)、[Commerce](src/main/java/hub/Commerce.java) | 只读权益、模拟激活、跨天分配。 |
| [retrieve.py](assistant/rag/retrieve.py)、[answers.py](assistant/copilot/answers.py) | 取教材片段、组合逐场建议、引用及变更说明。 |
| [Arena](assistant/arena)、[业务集成](tests/copilot.py) | 分别验证决策和真实授权、交易变化、持久化。 |

V1 仍由 [LangGraph](assistant/runtime/harness.py) 执行。未指定版本的旧客户端可继续使用。V2 沿用 Plan、约束解析、公开证据、HTTP 适配和文案校验，以一个异步循环管理动态工具、按日期展开的并发查询和一次冲突恢复。在断点上能同时看到候选、未满足依赖和调用余额。代价是要自己处理取消、状态校验与事件，缺少框架级检查点和长时恢复。当前单轮最长 25 秒，任务可以在下一轮重新取证。如果增加人工审批或长时预约，应重新评估可持久化图。

## 一次请求如何结束

```mermaid
flowchart TD
    A[消息、近期提问与账号开关] --> B{权限和任务边界}
    B -->|写交易或越权| N[拒绝或请求授权]
    B -->|偏好与反馈| H[返回草稿等用户确认]
    B -->|咨询和找馆| C[读取演示时钟，识别增量条件]
    C --> D{必要条件完整}
    D -->|缺城市或时段| Q[保留有效条件并追问]
    D -->|完整| E[载入 Skill 并生成证据需求]
    E --> F{工具动作}
    F -->|发现| G[解锁定义]
    G --> F
    F -->|可并行| I[教材、逐日查馆、获授权的本人权益]
    I --> J[硬筛选、软排序或跨日求解]
    J -->|无解| K[排除原因与调整选项]
    J -->|有候选| M[按需查评价、活动、日历并复核]
    M -->|首次冲突且还有预算| F
    M -->|仍冲突或超限| U[停止推荐并提示重查]
    M -->|证据完整| O[组合原文和业务事实，提交摘要]
```

- `POST /api/chat` 和 `/api/chat/stream` 带 `version: 2` 进入 V2。`message` 最多 500 字，`history` 最多六条用户原话。后续带 `conversationId`，改期和手动输入同路。浏览器不提交权威摘要、画像或票夹。
- 咨询要求教材，找馆要求查馆和复核，联合任务两者都要。多日任务先枚举窗口，再并行拉取每日证据，最后使用同一份账本。“优先用卡”缺授权时明确提示按单票估算。“必须用卡”则先请求授权。缺少知识依据时可以只给选馆信息并说明缺口。
- 采用 ReAct 的动作与观察交替、Plan-and-Execute 的先分解后求解，以及检查结果再纠错的思路。发生首轮复核冲突时只保留教材，重建各日业务证据并消耗剩余预算。连续冲突停止推荐。没有额外模型扮演反思者，界面和日志不记录私有推理。
- 开发时把检索、产品、评测和集成分工。应用运行时每轮只有一个决策者。馆、训练和费用三个角色需要共享同一版本的排期、预算与授权。拆成多个对话会多传用户信息，并引入多个账本相互冲突的问题。独立查询用协程并行。没有运行多模型辩论或其成本对照。

## 模型与工具

```mermaid
sequenceDiagram
    participant R as Python Runtime
    participant P as 决策器
    participant T as 工具
    participant A as 证据合成器
    opt 明确选择 Live 且预算足够
      R->>P: 脱敏提问与状态，要求 Reading
      P-->>R: 任务类型、字面条件与补充兴趣
    end
    loop 证据未齐且预算足够
      R->>P: 相关 Skill、原话、候选属性、已查摘要、可见定义
      P-->>R: 下一步动作或一批独立查询
      R->>R: 检查作用域、候选、参数、依赖和重复
      R->>T: 调用通过检查的动作
      T-->>R: 本轮证据、体积与耗时
    end
    R->>A: 已复核事实、练习原文与可行解
    A-->>R: 引用、候选、逐日费用与变更
```

`offline` 是同协议下的确定性策略。`local` 把工具名、摘要和原话交给回环 HTTP 的约束 JSON 解码，模型可选择动作顺序、单馆候选或 `discover/工具名`。`live` 先用结构化 `Reading` 补充软兴趣与任务分类，再用 Chat Completions Function Calling 选工具、检索短语、所需定义或候选。城市和运动需能从原话核实，补充窗口必须是用户给的完整日期，模型不授予权限。小模型沿用程序的初始解析，对隐含表达仍有限制。

证据需求是下限。动态暴露仅提供当前缺失项，全量模式提供作用域内全部定义，按需模式先给 `find_gyms`、`knowledge`、`confirm_gym` 及其余可请求的目录。未授权就从目录中去掉 `my_passes`。查到候选后才允许按编号复核及补查 `peer_samples`、`market`、`calendar`。模型可见参考距离、项目、票价、部分墙型标识、相关设施和预计增量费用，不读交易流水或商家自由文本。多日由求解器决策，推荐文案由经过检查的证据合成。

[漏识别评价探针](assistant/arena/probe.py) 模拟了想查评价的决策器。只有全量和按需模式能补查。首次离线对照中动态定义字节比全量少约 74%，三者通过数相同。默认选动态以节省定义。按需发现保留补查机会，但在小目录中多花的轮次可能抵消收益。详见[实验 B](AGENT_EVALUATION.md)。

## 多日账本

以“周三、周五晚上和周末下午练两到三次，优先用次卡，总预算 100 元”为例。时钟固定在周三 10 点。“周三、周五晚上”共享时段，周末展开成两个日期。未给城市时先追问。晚上默认 19 点、下午 15 点，默认 60 分钟，请在结果中核对实际时段。排期使用演示北京时间，登录、授权、重试使用真实时间。

1. 每个 `Slot(day,start,minutes)` 对应一份 `Choices`。检查整段开放、项目、可用墙、必要设施、单次票价和距离。单场票价限制与全计划新增总费用分开。最多取最近 25 家，每窗保留前 8 家，每馆选一面墙。超出范围时结果不代表全城最优。
2. 每日 `Benefit` 由 Java 用单轮授权和卡号生成临时标识，跨节点可比，换轮失效。不同日期对同一标识的核心属性矛盾时重查。期限规则见 [CommerceStore](src/main/java/hub/CommerceStore.java) 和 [Commerce.benefits](src/main/java/hub/Commerce.java)。
3. 按日期展开跳过、自付、已有单票、次卡和时间卡。必须用卡时不允许自付，且匹配指定类型。偏好抵扣时可用其他已有权益。同一张卡只剩一次时最多产生一次零元转移。入场须早于截止时刻。未激活卡首次模拟使用须在激活期限内，以首次入场加有效天数计算新截止。第二次已经超过原激活期限时仍需根据之前是否用过判断。
4. 动态规划的键是已安排场数、各权益的已用次数和模拟截止时间。到同一天、同一键的未来选择一样，仅保留累计费用最低、同价时排序罚分更小的路径。满足次数上下界和预算后优先多排，同场数优先少花费，再看偏好。最多七天、每天一个窗口，上限 30,000 次支付转移。用[500 组独立穷举](evidence/v2/arena/planner.jsonl)比对最优解集合和无解情况。
5. 复查每个建议时段和当轮钱包。初始 user1 能在江湾馆用卡三次，98 元是单次票价，整周新增为 0。商家核销四次后，能再用一次卡，另一次自付 88 元。收紧到 87 元，返回最低费用和修改建议。
6. “第三次”指上次已排出的第三场。要求维持其他安排时锁定未改窗口的馆与墙，重新计算各次付款。变更说明对比日期、馆、墙、付款类别、总价和次数。备选时段需重算。复核后的业务仍可能改变，实际进馆以交易检查为准。

[集成测试](tests/copilot.py)中的商家与用户操作有独立身份。助手不能购买、扣次、激活或创建流水。可对照[实际输入与结果](evidence/v2/checks/v2-integration.json)。

## Memory、身份与体验

| 层 | 保存内容和有效期 |
|---|---|
| 浏览器 | 最多六个会话，每个最多 30 轮。切换清除读卡勾选，退出时清理。刷新不恢复原文。 |
| `Summary` | 条件、任务、主题、窗口、次数、候选编号、上次排期引用和比较用报价。MySQL 的 guide_threads 保存最多 4,096 个 Java 字符，20 分钟滑动有效。无原卡记录、长期画像副本、访问令牌或完整聊天。 |
| 当轮 grant | Java 只存凭据摘要。有效期最长 35 秒，下一轮替代，结束即释放。只用于受控读接口。 |
| 长期画像 | [GuidePreferences](src/main/java/hub/GuidePreferences.java) 通过 GET、PUT、DELETE 保存登录用户确认后的等级、项目、目标、墙型、可用时间、停车与偏好价。暂停仍保留记录，删除后回读空配置。 |
| 过程证据 | 排期、商品、反馈、票卡分配只供本轮使用。页面历史回答不能代替下轮查证。 |

`GuideAccess.begin` 锁定会话，检查用户会话摘要、协议与时间。匿名会话以不可预测标识为持有凭证。`complete` 按修订号和有效会话更新。旧请求完成过晚则返回 409，避免覆盖后来的撤权或改期。没有数据库事务跨越模型调用。撤权标记在清空条件后仍有效，旧的勾选不能恢复。再次主动授权由 Java 处理。V15、V16 迁移保留原用户和旧路径，V1 卡查询不能用 V2 凭据。

`bind` 在临时副本上应用启用中的偏好。明确的日期、费用、设施和墙型优先。暂停或删除后不再投影原偏好。“以后帮我记住”只返回草稿。连续两次肯定带停车条件的推荐，可预填一项停车建议，负反馈将计数归零。建议可丢弃，保存后仍可暂停或删除。此实验没有真实用户研究支持。没有自动改代码、写 Skill 或跨用户学习。

[实验 C](AGENT_EVALUATION.md) 比较最近六问、结构化摘要、摘要加两问、摘要加相关指代原话。后三者都保留了六组九轮任务。近期组同时移除应用状态，失去候选顺序与前文条件，六组均有失败。默认按需选择，对纯咨询只带主题。保留原话对真实生成模型的增益还需独立验证。

## MCP、Skills 与资源管理

- **Tool** 是有入参和观察结果的动作。Function Calling 把当前允许的定义交给模型，Python 检查返回值并调度。模型拿不到任意 URL、SQL、用户编号参数或购票函数。
- **MCP** 提供跨进程的发现与调用协议。先执行 `./demo mcp-install`。客户端使用仓库根目录、可执行命令 `./demo`、唯一参数 `mcp`，或项目虚拟环境 Python 加 `-m assistant.mcp_server`。默认读 Java A。`./demo mcp-test` 用 SDK 拉起子进程，执行初始化、发现、输入输出 Schema 校验、正常和错误调用、直接调用等价检查及私有工具拒绝。仅公布 `gyms`、`calendar`、`knowledge`。应用内部直接调用，避免进程启动和二次序列化。[神经检索启用时的实测](evidence/v2/checks/mcp-neural.json)冷启动约 1.72 秒，一次观测无法预测常驻延迟。
- **Skill** 描述工作顺序、参考资料和产物。扫描[受信目录](assistant/copilot/skills)，只读 SKILL.md 元数据并要求名称与目录一致。按技术、找馆、联合、计划载入一到两份正文，联合任务组合技术和比较。只支持此处用到的 front matter 子集，没有远程安装或第三方命令执行。

| 层 | 边界 |
|---|---|
| Python | 12 个并发槽，离线整轮 14 秒，模型模式 25 秒。Java 桥 30 秒，最多 48 个事件。浏览器取消后服务器可能仍完成已发出的只读请求。 |
| 决策 | 最多 6 个阶段、8 个工具动作，每批最多 5 个。工具限 8 秒。批量检查依赖、参数、候选和重复。非法批次不执行，剩余预算允许时切换离线。 |
| 供应商 | 单次至多 15 秒。工具决策约 19 秒后主动切换离线，约 21 秒截止在途决策，为复核留时间。通用动作消息与定义合计 24,576 字节，单个工具摘要上限 4,096 字节。 |
| Java | 白名单端口和 GET 路径，单次 2 秒，响应上限 256 KiB。连接故障与 502、503、504 最多重试一次。权限、超时和结构错误不视为无结果。 |
| 成本 | `CLIMBHUB_MODEL_` 后接 `MAX_ROUNDS`、`MAX_CALLS`、`TIMEOUT_SECONDS` 和 `MAX_COMPLETION` 可收紧上限。通用输出最多 900 Token，本地动作最多 120。`TOKEN_BUDGET` 据已返回用量触发停止或降级，不能取消最后一笔已发生的费用。 |

Trace 显示批次、查询耗时、可见定义、调用量、排除项、引用及回退原因。首次响应指第一份完整决策到达。输入、输出、缓存用量按实际报告分别记录。通用 Schema 字节不等于本地模型实收 Token。FastAPI 日志仅打印核心运行指标。页面仍可能含用户表达，只用虚构资料。

## 本地生成与复跑

默认启动只使用确定性决策器。神经检索和生成模型互相独立，单开任意一个均可。Linux CPU 实测使用 [llama.cpp b8175](https://github.com/ggml-org/llama.cpp/releases/tag/b8175) 的 llama-server。macOS 可用 Homebrew 安装 llama.cpp，版本变更时用 `llama-server --help` 核对参数，优先选 arm64 二进制。先按 [README](README.md) 启动 Java，在另一个终端于根目录执行以下命令。

```bash
./demo local-model --download
llama-server --host 127.0.0.1 --port 18748 -t 3 -c 8192 --parallel 1 \
  --jinja --reasoning-budget 0 --chat-template-kwargs '{"enable_thinking":false}' \
  -m .run/models/Qwen3-0.6B-Q4_K_M.gguf
```

[下载器](assistant/local_model.py) 只读取公开 npm 的 `tripilot-model-qwen-part-1` 至 `-5` 的 `0.1.0-alpha.1` 版本数据。对应[分发清单](https://www.npmjs.com/package/tripilot-model-qwen)标明 Apache-2.0 和 [unsloth/Qwen3-0.6B-GGUF 的修订](https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/tree/50968a4468ef4233ed78cd7c3de230dd1d61a56b)。已实际执行下载器，合并后 396,705,472 字节，SHA-256 为 `ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a`。模型未提交。只有显式指定下载才会拉取权重。

```bash
./demo local-model
./demo agent-eval --mode local --model Qwen3-0.6B-Q4_K_M --experiment B --case j-foot --strategy all
./demo agent-eval --mode local --model Qwen3-0.6B-Q4_K_M --experiment B --case range --strategy dynamic
CLIMBHUB_MODEL_MODE=local ./demo up
```

单题探针独立运行两次请求，先让模型选择工具，再检查从第一段证据生成的一句中文及引文标记。`[1]` 存在并不自动证明支持关系。[实测保存了原文及输出](evidence/v2/checks/qwen.json)。产品使用受控证据合成，避免让生成模型填票价。`CLIMBHUB_MODEL_URL` 可改成本机回环的 OpenAI 兼容 chat/completions 完整路径，`CLIMBHUB_MODEL_NAME` 指定模型。切回默认模式用 `CLIMBHUB_MODEL_MODE=offline ./demo up`。模型服务器单独用 Ctrl+C 关闭。

### 小样本能证明什么

首测 `j-foot` 三种策略均触发回退。约束解码剔除重复和过早的动作后，[同题复测](evidence/v2/checks/local-retest)三次都由模型选完动作。随后又为候选补充受控公开属性，为本地发现提供具体工具名。下表记录 `6bb15a8` 上四次真实推理。依次运行，Java 在同机，CPU 负载和缓存会影响耗时。知识库使用 auto 与已安装的语义索引，票夹为 Arena 模拟。每种条件一次，不能据此给策略排名。

| 样例与策略 | 模型调用 | 已报告输入 / 输出 | 首次 / 全程 ms | 实际接管 |
|---|---:|---:|---:|---|
| [活动、营业和评价，按需](evidence/v2/checks/local-all-tools/raw.jsonl) | 4 | 1430 / 43 | 4728 / 21342 | 最后由离线策略补查 |
| [剩一次卡安排多日，动态](evidence/v2/checks/local-range/raw.jsonl) | 4 | 2370 / 54 | 8151 / 20286 | 无，模型选工具，程序算两场共 88 元 |
| [用卡与精准踩点，全量](evidence/v2/checks/local-j-pass/raw.jsonl) | 4 | 1883 / 41 | 4309 / 21227 | 最后由离线策略复核 |
| [脚法咨询，动态](evidence/v2/checks/local-k01/raw.jsonl) | 1 | 326 / 12 | 2789 / 3757 | 无，工具检索后直接展示证据 |

四次应用结果符合自动断言，其中两次产生 `provider_unavailable`。只汇总实际收到的用量。失败者最后一轮未收到用量，无法据此计算全部消耗。终端进程与小模型部署均只监听本机。

### 外部模型的边界

未发出外部生成请求。适配器由 `httpx.MockTransport` 验证，供应商 Schema 子集、用量、缓存与延迟均需另行实测。取得授权后可在专用终端以安全方式设置 `CLIMBHUB_MODEL_KEY`、`CLIMBHUB_MODEL_NAME` 和 `CLIMBHUB_MODEL_URL`（完整 HTTPS 地址）。V2 单题入口为 `./demo agent-eval --mode live --confirm-provider --case j-foot --strategy dynamic --experiment B`。省略 `--case` 会运行所选集合，重复 `--model` 可做同端点多模型对照。浏览器用 `CLIMBHUB_MODEL_MODE=live ./demo up`。外部模式可能发送脱敏后的原话、条件和候选特征，模式开关与读卡授权作用不同。只用虚构问题，勿将密钥写入仓库或评分记录。V1 的 `./demo live` 仍是独立入口。

## 开发前查阅过的资料与取舍

下列为公开仓库中的文档、规范或 README，阅读范围不等同于安装和运行这些框架。链接指向上游，内容可能继续更新。

| 资料 | 落到本工程的决定 |
|---|---|
| [LangGraph](https://github.com/langchain-ai/langgraph/tree/main/libs/langgraph)、[LangChain](https://github.com/langchain-ai/langchain)、[Hello Agents](https://github.com/datawhalechina/hello-agents) | V1 的状态与工具接口继续复用。V2 把分支放到普通 Python 函数中，避免为一次有界请求引入第二套调度及持久化。 |
| [OpenAI Agents SDK 运行说明](https://github.com/openai/openai-agents-python/blob/main/docs/running_agents.md)、[Pi agent core](https://github.com/earendil-works/pi/tree/main/packages/agent) | 区分一次用户请求和多轮模型决策，以工具事件、终止条件和最大轮次组织循环。保留直接 HTTP，便于替换本地服务和测试畸形响应。 |
| [Anthropic Cookbook 的 Agent 工作流](https://github.com/anthropics/anthropic-cookbook/tree/main/patterns/agents)、[TradingAgents](https://github.com/TauricResearch/TradingAgents) | 借鉴路由、并行、检查与修复。独立角色更适合需要不同观点的研究。当前最难的部分是共享约束，选单 Agent 与独立求解器。 |
| [Hermes Agent](https://github.com/NousResearch/hermes-agent)、[Agent Skills 规范](https://github.com/agentskills/agentskills/blob/main/docs/specification.mdx) | 复用公开的元数据和按需加载思想。把经验候选交回用户审阅，限制为受控偏好字段。 |
| [MCP tools 2025-11-25](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2025-11-25/server/tools.mdx) | 通过 SDK 初始化、工具发现、输入和输出 Schema、结构化内容与错误返回向外提供公共能力。 |
| [All-in-RAG](https://github.com/datawhalechina/all-in-rag)、[Qdrant](https://github.com/qdrant/qdrant)、[Ragas](https://github.com/explodinggradients/ragas) | 分开评价召回、引用定位和语义支撑。此规模精确搜索简单可查。自建独立判分，避免需要外部裁判密钥。模型、特征训练和成本见 [RAG 设计](RAG_DESIGN.md)。 |

任务指定的 [DeepSeek Harness 地址](https://github.com/deepseek-ai/deepseek-harness) 在本次读取 main 分支 README 时返回 HTTP 404，未据此推断其内部实现。模型分发站的直接访问也受限，检索权重和本地生成权重均使用校验过的公开分发包。
