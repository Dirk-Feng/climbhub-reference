# 找馆助手

[Copilot V2](../AGENT_V2_ARCHITECTURE.md) 的入口是 [copilot/runtime.py](copilot/runtime.py)。默认查本地 Java 演示实例和 [中文教材](rag/docs)，可选 [BGE、精排](../RAG_DESIGN.md) 和本地 Qwen。实验使用 [Arena](../AGENT_EVALUATION.md)。真实外部模型未测。下文仅记录 V1 旧协议的验证方式。

## 启动

在仓库根目录运行 `./demo up`。统一脚本使用 Python 3.11+，创建 `.run/venv` 并安装 [requirements.txt](requirements.txt)。进入 [岩友端](http://127.0.0.1:18742/) 的「找馆助手」，先点示例问题，再追加「必须有停车场。」「必须在离我 1 公里以内。」。查询本人次卡需要登录并勾选授权。说“不再查询我的次卡”后清空条件也不会恢复读卡，可主动重新勾选再提问。

独立调试 Python 时，确保 Java 已运行且 18741 端口空闲，再执行 `.run/venv/bin/python -m assistant`。FastAPI 只监听 `127.0.0.1:18741`。单独启动默认查询 Java A 的 18740 端口。统一脚本设置 `CLIMBHUB_JAVA_URL=http://127.0.0.1:18749/api/`，通过 Caddy 路由到两台实例。客户端从 Java 的 `POST /api/chat/stream` 进入。

## 验证

以下命令都在仓库根目录执行。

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
| `./demo eval --yes` | **清空并重建本项目专用演示卷**，按上述验证流程生成离线回归、原评测与 116 个场景的[对照结果](../AGENT_DESIGN.md#冻结的-116-个场景)，输出在 `.run/` |
| `./demo live` | 有独立凭据并取得调用授权后，才可运行的公开问题验证，可能计费。见[真实模型验证](../AGENT_DESIGN.md#真实模型的独立验证) |

Python 跨服务脚本需要初始演示数据、2026-06-10 10:00 固定北京时间、离线模式和完整双实例部署。先于会改变 user1 权益或商家排期的其他测试执行。合成故障数据仅在单元和协议测试使用。真实模型的对照命令和降额配置见[模型验证](../AGENT_DESIGN.md#真实模型的独立验证)。

当前代码入口为 [runtime/api.py](runtime/api.py) 和 [runtime/harness.py](runtime/harness.py)。顶层 [guide.py](guide.py) 等模块保留第一轮基线，部分时间解析和展示名称清洗函数由新版复用。
