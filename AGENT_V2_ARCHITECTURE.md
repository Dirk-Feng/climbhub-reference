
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
