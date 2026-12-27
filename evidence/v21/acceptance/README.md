# V2.1 验收档案

本目录归档一次连续的串行验收。环境为 Linux x86_64，CPU 配额 4 核，共享机器，非独占负载。实际执行时间见 [progress.txt](progress.txt)。日期用北京时间，业务演示时钟固定为 2026-06-10 10:00。新远端副本、应用依赖和索引按参考仓库准备，复用本机已有的 Maven、包管理器缓存、容器镜像及校验过的回环模型文件。仅重建此项目专用卷。

| 文件 | 阅读方式 |
|---|---|
| [环境](doctor.txt)、[总进度](progress.txt)、[状态](status.txt) | 每个阶段开始行依次为时间、实际 HEAD、名称与命令，紧接一行结束时间和退出码。运行时固定为 `91cf78b`。本目录不含模型权重或私有凭证 |
| [V1](v1.txt)、[V2](v2.txt)、[重置](reset.txt)、[Python](tests.txt) | 提取 stdout 的启动、测试数、结果与命令行，省略构建依赖列表、进程日志和访问日志。原始冻结问答在 [round3.json](round3.json)，更早的基础对照另见 [original.json](original.json)。[重启](persistence.json)只导出行数和摘要 |
| [V2 联调](v2-integration.json) | 真实演示库的改期、换线、余次、跨实例偏好和到期时刻。与模拟业务快照的问答实验分开 |
| [词法](lexical)、[神经检索](retrieval) | 原始检索、运行配置、索引与分组汇总。模型摘要见 [models.json](models.json)。[构建](build.txt)、[向量化](vectors.txt)、[公开工具](mcp.json)、[启用神经检索的公开工具](mcp-neural.json) |
| [基础策略](offline)、[改写检索策略](arena) | V2 冻结题两轮各 392 条配置，原始样本含重叠消融。公开业务读 Java，票夹及部分变更为快照。无生成模型调用 |
| [枚举](planner.jsonl)、[独立题回归](independent)、[本地模型回归](local) | 500 个种子，64 个同题会话，27 个会话的配对模型试验。两次复跑采用同一 Python 代码摘要、同一冻结指纹。模型服务器启动参数见[报告](../../../V21_DELIVERY.md)，独立子集只使用本机回环与合成业务 |
| [消费者](v21.txt)、[看板](review.txt) | 当前验收点的浏览器结果。最后一轮本地模型结束后，`6897376` 才能把这次归档加入界面，补跑记录与截图在[最终界面](../web/final) |

在仓库根目录运行 `.run/venv/bin/python -m evidence.v21.verify` 即可核对。脚本会检查原始记录中的输入、章节、评分、用量和配置，不能从日志反向证明外部交易历史或专业技术正确性。

之前运行的失败、初次和其他同题记录另存于 [legacy](../legacy)、[independent](../independent)、[local](../local)、[harness](../harness) 和 [rag](../rag)。首次干净验收未通过后快进了该试验副本并重新构建验证快捷改期。没有用局部重试结果替代本目录的完整新验收。
