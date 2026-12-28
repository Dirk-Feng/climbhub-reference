# ClimbHub Reference

本地运行的多商家攀岩参考系统。岩友找馆、咨询助手、抢票、收通知，商家在不同门店核销同一张卡，平台治理主体与内容。全部主体、坐标、权益、订单均为虚构，支付只模拟成功确认。项目由 AI 在独立参考仓库实现，用于演示、复现实验与源码学习。

**V2.2** · [交付与合并建议](V2_2_DELIVERY.md) · [统一架构和学习路线](SYSTEM_ARCHITECTURE.md) · [本轮证据](evidence/v2.2) · [M5 复现](MAC_M5_REPRODUCTION.md) · [进度](V2_2_PROGRESS.md)

默认离线决策、中文 BM25 与本地 Java 数据。票夹需逐轮授权，用户手动确认偏好和支付。无付费模型、真实地图定位服务或真实支付。参考资料未经专业审校，不能代替现场安全教学。

## 从零启动

Linux 或 macOS 需要 JDK 21、Maven 3.9、Node.js 22.12+ 与 npm、Python 3.11/3.12（含 venv 和 pip）、curl、Docker Engine 25+ 与支持 `start_interval` 的 Compose 2.20.2+。先运行 Docker Desktop 或 Docker Engine。首次下载依赖与 Caddy 2.10.2，需要访问 Maven Central、PyPI、npm、Docker Hub 和 GitHub Releases。Apple Silicon 选原生 arm64 工具链，16 GB 设备建议先给 Docker 3–4 核、4 GB，完整验收可试 5–6 GB。实测环境为 Linux x86_64，未实测 Mac。

```bash
git clone --branch codex/integration-v2.2 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
export CLIMB_INSTANCE=v22 CLIMB_PORT_BASE=19740
./demo doctor
./demo up
./demo status
```

`up` 构建并启动双实例，空库自动执行 Flyway。正常顺序升级保留本项目数据。若旧 Agent 库已到 V15/V16 却缺 14.1–14.4，先停机备份，在独立副本按 [迁移演练](src/test/java/hub/BranchMigrationIT.java) 补齐并校验，再决定是否切换。普通启动不启用乱序迁移。`./demo logs` 看最近日志，`./demo down` 停止进程和容器并保留卷。应用和数据库只监听本机。Java 仅在启动器下开启演示身份。请勿公开部署，演示密码没有生产用途。

| 入口 | 初始演示身份 |
|---|---|
| [岩友](http://127.0.0.1:19742/) | 点「模拟登录」选 user1 林小满（已有乙馆次卡）或 user2 陆青（空票夹） |
| [商家](http://127.0.0.1:19742/merchant/) | owner1 管理甲、乙、丙，owner2 管理丁。shop1 至 shop4 仅限各自门店 |
| [平台](http://127.0.0.1:19742/platform/) | platform |

管理端点击演示账号填入初始密码 `Climb123!`。新开户或重置时只显示一次临时凭证，首次登录强制改密。各入口独立登录退出，可同时开三个标签页。

[助手](http://127.0.0.1:19742/#chat) 可切换 V1 找馆或 V2 规划。[Arena](http://127.0.0.1:19742/arena.html) 独立浏览历史实验汇总。新跑的原始记录留在实例目录，不自动替换历史基线。

## 约 12 分钟体验路线

1. 前 3 分钟，用岩友端浏览地图和云栖馆。选 V1 找馆示例，随后用 shop1 为「晨光缓板」安排明天 14–18 点换线。再问应改荐江湾馆。解除安排后复查。
2. 第 4–6 分钟，user2 在云栖馆购买双馆通用 5 次卡，模拟支付。在票夹复核适用门店，查看订单和站内通知。切到 V2，勾选授权并问「杭州周三和周五晚上，安排两场捏点训练，只使用次数卡」。查看引用、每场余次，再改第二场时间。
3. 第 7–10 分钟，用 shop2 在江湾馆按卡号核销，岩友评价后再查计划。店员撤销后复查票夹、反馈和费用。owner1 比较甲店销售与乙店到店。
4. 最后两分钟，platform 按订单核对投递回执与审计，查看当前节点指标。在 Arena 比较首次与复测，区分离线、模型和回退结果。

### 只调 Java 与快速验证

在已停止本实例进程后，`./demo dev` 只启动 MySQL、Redis、Kafka，输出 IDEA 启动 hub.Reference 所需的参数。`./demo single` 再由启动器托管一个 JVM。两者都可以追加 `--assistant` 让离线助手直读本机第一个节点。轻量模式不启动 Caddy 或 Web。IDEA 手动启动的 JVM 也要手动停止。多门店、交易、消息和数据访问仍使用实际实现。

```bash
mvn test
python3 -m unittest discover -s tests -p 'test_*.py'
python3 -m unittest discover -s experiments -p test_gateway.py
(cd web && npm ci && node --test browser-lab.test.mjs payment-recovery.test.mjs)
# 以下需要 Docker，本地真实 MySQL 独立集成
mvn verify
```

在全新固定时钟双节点 `./demo up` 后，`CAPTURE=1 ./demo check --yes` 独立运行普通购买恢复、关标签登录查回、消息、商品、前台核销和核账。需要 Chromium，会写入虚构数据，不清卷。该命令用来验证没有主浏览器订单的情形。若已手动购买或改过种子数据，请换新实例，避免污染验收前提。完整命令另见下文。

以下专项共用 `./demo up` 启动的离线双节点，在各自干净的测试实例上串行选择。都保留卷，均写入演示数据。先保存有价值的数据，切换实例前先停止当前实例。

| 命令 | 作用 |
|---|---|
| `./demo journey --yes` | 仅三端主浏览器流程与三笔新订单追踪，自动采集截图 |
| `./demo recovery --yes` | 临时替换本实例助手，给一次真实单馆读取设置过期时限，验证跨节点追问，随后恢复助手 |
| `./demo linkage --yes` | 暂停助手完成交易，再恢复，用 user2 空票夹验证新购卡、跨店核销、撤销与规划 |
| `./demo v2-check --yes` | 仅 V2 的接口与持久化部分，含写入与整栈重启 |

## 助手实验

在固定时钟、原始种子数据上运行。实例内虚拟环境为 `.run/v22/.run/venv`。按需启用独立实验，默认启动不下载模型。

```bash
./demo rag-build --rebuild
./demo rag-eval --lexical --split all
./demo agent-eval --experiment B --strategy dynamic --split all
./demo agent-eval21
./demo mcp-test
./demo mcp-install
./demo mcp                  # stdio 只读服务
```

本地模型、神经检索与外部 API 的配置和授权边界见 [Mac 指南](MAC_M5_REPRODUCTION.md)、[模型协议](AGENT_V2_ARCHITECTURE.md) 和 [检索](RAG_DESIGN.md)。外部接口需自行授权，可能收费。

业务时间默认固定在北京时间 2026-06-10 10:00。可通过 `CLIMB_TIME=live ./demo up` 切换实时时钟，届时种子活动和卡可能已经过期。会话、授权、缓存与重试一直使用真实时钟。常规体验使用离线模型模拟器，读取真实本地 Java API，无需密钥。经授权且自行配置后，`./demo live` 单独验证真实模型，可能产生费用。该命令沿用 V1 模型探针。V2 批量入口为 `./demo agent-eval`，外部模式需要单独授权。

## 复现实验

下列命令均须显式传 `--yes`，会删除 **此 Compose 项目专用 MySQL / Kafka 卷及缓存**，从空库重新启动。不要并行运行。完整测试需要系统 Chromium，可设 `CHROMIUM_PATH` 或先执行 `(cd web && npm ci && npx playwright install chromium)`。Testcontainers 还需要 Docker API 可访问。

```bash
./demo v2-test --yes         # V2 浏览器、跨实例授权、换线、余次与偏好持久化
CAPTURE=1 ./demo test --yes  # Java、MockMvc、独立 MySQL、离线评测、Playwright、竞争与总账
./demo concurrency --yes     # 限购、回滚、双实例跨店竞争、滚动重启
./demo perf --yes            # SQL、抢购、消息、缓存与线程池
./demo soak --yes            # 离线混合请求，默认持续 900 秒
./demo levels --yes          # 1、4、8、12、16 并发，达到停止条件就进入恢复段
./demo contention --yes      # 两节点三种准入策略，三轮交替及业务核账
./demo gateway --yes         # 比较两种探针，短暂停顿及真实进程退出
./demo faults --yes          # 本实例的助手、Redis、Kafka 和 Java 故障与恢复
./demo eval --yes            # 离线规则、工具协议、多轮对照
./demo reset --yes           # 恢复初始演示
```

以上各专项和 test、check、eval、concurrency、v2-test 各自在 `.run/$CLIMB_INSTANCE/acceptance/<运行号>/` 保存结果。命令会打印编号，`report.json` 列出每步 passed、failed、blocked 或 not_run。running 表示尚无最终结论。即使后续步骤通过，前面失败仍令整轮退出非零。浏览器与追踪记录见该目录下的 evidence，CAPTURE=1 启用原有采集检查。独立性能与故障实验仍写入实例的 evidence/performance 和 .run，同实例下一次实验可能覆盖这些文件，请先另存。实验后可用 `./demo up` 保留数据并退出故障注入模式。统一入口依赖当前 checkout 的 `.run`，不要同时从另一个目录启动同名 Compose 项目。端口冲突先检查 `./demo status`。

每个终端沿用相同的两个变量。实例名以小写字母开头，最多 16 位小写字母或数字。起始端口取 19000 至 49000 的整十数，保留连续 10 个。多个 checkout 要选不同端口段。启动器以实例和路径计算 Compose 项目名，检查容器、网络与卷标签，渲染 V1 的本机端口和脚本，构建、PID、进程日志均在实例目录。不要直接在根目录执行 compose、故障脚本或把实例目录移到别处复用。示例和 V1 历史文档若出现 1874x，须按实际实例换算。使用本机 Unix socket 的 Docker context，Mac 上先确认 `docker info`，如 Testcontainers 无法发现 Desktop，可按本机 context 设置 `export DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"`。

`mvn test` 执行单测，`mvn verify` 自动加入匹配 *IT 的五个真实 MySQL 测试套件。整栈入口先执行 package，再在同一构建上运行 Failsafe 的 integration-test 和 verify，随后执行离线回归、三端和恢复验证。不要在同一工作目录并行执行多个 Maven 构建。

仓库提供 [自托管 Jenkins 流水线](Jenkinsfile)，要求专用、可重建的 Linux 节点。未连接远程执行器。Spring Boot 默认使用 JUnit Jupiter 6.0.3，也可用 `mvn -Djunit-jupiter.version=5.14.3 test` 在 JUnit 5 上复跑领域测试。

## 工程入口

Vue 3 / TypeScript / Vite 19742 → Caddy 19749 → Java 21 / Spring Boot 4 / Security / MyBatis 19740 与 19744。Python FastAPI / Pydantic 19741，V1 用 LangGraph，V2 用异步决策循环。Compose 管理 MySQL 8.4 19743、Redis 7.4 19745 与 Apache Kafka 3.9.1 19746。平台可访问 `/api/platform/metrics` 和直连 Java 或网关的 `/actuator/prometheus`，需平台 Bearer。

- [架构和数据流](ARCHITECTURE.md) · [工程决策](ENGINEERING_DECISIONS.md) · [接口](CONTRACT.md) · [交易](COMMERCE.md) · [商城](MARKET.md)
- [助手实现与模型接入](AGENT_DESIGN.md) · [性能与原始数据](PERFORMANCE.md) · [缺陷记录](BUG_AND_EXPERIMENT_LOG.md)
- [面试学习](INTERVIEW_GUIDE.md) · [验收矩阵](ACCEPTANCE.md) · [进度](PROGRESS.md) · [三端交互](WEB.md) · [第二轮截图](evidence/screens)

| 目录 | 从这里开始 |
|---|---|
| `src/main/java/hub`、`src/main/resources/db/migration` | Java 领域、权限、消息与版本化 SQL |
| `assistant/runtime`、`copilot`、`rag`、`arena*`（均在 assistant 下） | V1、V2 决策、检索与评测 |
| `web/src`、`web/*.mjs` | Vue 三端、Arena、浏览器验收 |
| `infra`、`tests`、`src/test`、`experiments` | 隔离启动、跨服务验证、Java 测试和可选实验 |

## 历史基线

**历史 V1.1.2** · [中文交付与未通过项](V1_1_2_DELIVERY.md) · [工程审查](V1_1_2_ENGINEERING_REVIEW.md) · [Mac M5 16 GB 本地指南](MAC_M5_REPRODUCTION.md) · [独立证据](evidence/v1.1.2) · [V2.1 合流方案](V2.1_INTEGRATION_PLAN.md) · [后端面试练习](BACKEND_INTERVIEW_GUIDE.md)

整轮验收退出 1，36 项通过、4 项失败、1 项阻塞。前台撤销定位已修复并通过 13 步定点复测，整轮状态保留。详见[稳定性复核](STABILITY_REPORT.md)和[逐项状态](evidence/v1.1.2/core/report.json)。

**历史 V1.1.1 稳定性专项** · [中文交付](V1_1_1_DELIVERY.md) · [Mac M3 复现](MAC_M3_REPRODUCTION.md) · [验收结论](STABILITY_REPORT.md) · [性能分析](PERFORMANCE_ENGINEERING.md) · [网关对照](GATEWAY_EXPERIMENT.md) · [热点交易](HOTSPOT_ENGINEERING.md) · [助手通信](ASSISTANT_STABILITY.md) · [原始记录与复算](evidence/v1.1.1)

**V1.1 后端专题** · [交付与合流](V1_1_DELIVERY.md) · [实测记录](V1_1_ACCEPTANCE.md) · [部署与事务](BACKEND_ARCHITECTURE.md) · [数据库](DATABASE_OPTIMIZATION.md) · [缓存](REDIS_DESIGN.md) · [消息与日报](KAFKA_RELIABILITY.md) · [观测](OBSERVABILITY.md) · [容量](CAPACITY_REPORT.md) · [面试与技术栈](BACKEND_INTERVIEW_GUIDE.md)

**历史 V1 第三轮交付** · [中文报告](ROUND3_DELIVERY.md) · [实测矩阵](ACCEPTANCE.md) · [三端截图](evidence/round3/screens) · [技术栈与源码](TECHNOLOGY.md) · [现场演示](DEMO_GUIDE.md)
**V2.1 攀岩助手** · [中文交付报告](V21_DELIVERY.md) · [改期与来源截图](V21_WEB.md) · [支付、求解和工具](V21_ENGINEERING.md) · [独立评测与本地推理](V21_EVALUATION.md) · [教材、引用与性能](V21_RAG.md) · [源码与面试](V21_INTERVIEW.md)

**V2 归档** · [交付报告](AGENT_V2_DELIVERY.md) · [图解架构](AGENT_V2_ARCHITECTURE.md) · [界面与截图](WEB_V2.md) · [知识检索](RAG_DESIGN.md) · [独立评测](AGENT_EVALUATION.md) · [源码与面试](AGENT_INTERVIEW_GUIDE.md)
