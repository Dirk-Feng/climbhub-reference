# ClimbHub Reference

本地运行的多商家攀岩参考系统。岩友找馆、咨询助手、抢票、收通知，商家在不同门店核销同一张卡，平台治理主体与内容。全部主体、坐标、权益、订单均为虚构，支付只模拟成功确认。项目由 AI 在独立参考仓库实现，用于演示、复现实验与源码学习。

**当前 V1.1.2** · [中文交付与未通过项](V1_1_2_DELIVERY.md) · [工程审查](V1_1_2_ENGINEERING_REVIEW.md) · [Mac M5 16 GB 本地指南](MAC_M5_REPRODUCTION.md) · [独立证据](evidence/v1.1.2) · [V2.1 合流方案](V2.1_INTEGRATION_PLAN.md) · [后端面试练习](BACKEND_INTERVIEW_GUIDE.md)

整轮验收退出 1，36 项通过、4 项失败、1 项阻塞。前台撤销定位已修复并通过 13 步定点复测，整轮状态保留。详见[稳定性复核](STABILITY_REPORT.md)和[逐项状态](evidence/v1.1.2/core/report.json)。

**历史 V1.1.1 稳定性专项** · [中文交付](V1_1_1_DELIVERY.md) · [Mac M3 复现](MAC_M3_REPRODUCTION.md) · [验收结论](STABILITY_REPORT.md) · [性能分析](PERFORMANCE_ENGINEERING.md) · [网关对照](GATEWAY_EXPERIMENT.md) · [热点交易](HOTSPOT_ENGINEERING.md) · [助手通信](ASSISTANT_STABILITY.md) · [原始记录与复算](evidence/v1.1.1)

**V1.1 后端专题** · [交付与合流](V1_1_DELIVERY.md) · [实测记录](V1_1_ACCEPTANCE.md) · [部署与事务](BACKEND_ARCHITECTURE.md) · [数据库](DATABASE_OPTIMIZATION.md) · [缓存](REDIS_DESIGN.md) · [消息与日报](KAFKA_RELIABILITY.md) · [观测](OBSERVABILITY.md) · [容量](CAPACITY_REPORT.md) · [面试与技术栈](BACKEND_INTERVIEW_GUIDE.md)

**历史 V1 第三轮交付** · [中文报告](ROUND3_DELIVERY.md) · [实测矩阵](ACCEPTANCE.md) · [三端截图](evidence/round3/screens) · [技术栈与源码](TECHNOLOGY.md) · [现场演示](DEMO_GUIDE.md)

建议先从[前台断网恢复](evidence/round3/desk/after.json)、[下单提交前回滚](src/test/java/hub/CheckoutIT.java)或[助手的 116 例对照](AGENT_DESIGN.md#冻结的-116-个场景)挑一条路径，按测试进入源码。所有模型评测使用离线决策和本地业务接口，真实供应商尚未验证。

## 从零启动

Linux 或 macOS 需要 JDK 21、Maven 3.9、Node.js 22.12+ 与 npm、Python 3.11/3.12（含 venv 和 pip）、curl、Docker Engine 25+ 与支持 `start_interval` 的 Compose 2.20.2+。先运行 Docker Desktop 或 Docker Engine。首次下载依赖与 Caddy 2.10.2，需要访问 Maven Central、PyPI、npm、Docker Hub 和 GitHub Releases。Apple Silicon 选原生 arm64 工具链，16 GB 设备建议先给 Docker 3–4 核、4 GB，完整验收可试 5–6 GB。实测环境为 Linux x86_64，未实测 Mac。

```bash
git clone --branch codex/backend-v1.1 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
export CLIMB_INSTANCE=v11 CLIMB_PORT_BASE=19740
./demo doctor
./demo up
./demo status
```

`up` 构建并启动双实例，空库自动执行 Flyway。已有本项目数据会保留并迁移。`./demo logs` 看最近日志，`./demo down` 停止进程和容器并保留卷。应用和数据库只监听本机。Java 仅在启动器下开启演示身份。请勿公开部署，演示密码没有生产用途。

| 入口 | 初始演示身份 |
|---|---|
| [岩友](http://127.0.0.1:19742/) | 点「模拟登录」选 user1 林小满（已有乙馆次卡）或 user2 陆青（空票夹） |
| [商家](http://127.0.0.1:19742/merchant/) | owner1 管理甲、乙、丙，owner2 管理丁。shop1 至 shop4 仅限各自门店 |
| [平台](http://127.0.0.1:19742/platform/) | platform |

管理端点击演示账号填入初始密码 `Climb123!`。新开户或重置时只显示一次临时凭证，首次登录强制改密。各入口独立登录退出，可同时开三个标签页。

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

## 先体验这三件事

1. 打开岩友端助手，采用示例问题。在甲馆给「晨光缓板」安排明天 14–18 点换线，再问一次。观察推荐从甲变为乙，展开轨迹核对依据。
2. user2 在商城买双馆特惠票。看订单、票夹和异步站内通知。owner1 切到乙馆按卡号核销，评价后再撤销。销售记在甲，到店记在乙。
3. 平台查看订单、审计和消息投递。用同品牌另一主体的 shop4 查询这张卡，验证主体隔离。完整路线见 [现场演示](DEMO_GUIDE.md)。

业务时间默认固定在北京时间 2026-06-10 10:00。可通过 `CLIMB_TIME=live ./demo up` 切换实时时钟，届时种子活动和卡可能已经过期。会话、授权、缓存与重试一直使用真实时钟。常规体验使用离线模型模拟器，读取真实本地 Java API，无需密钥。本分支启动器固定离线模式并过滤模型密钥。

## 复现实验

下列命令均须显式传 `--yes`，会删除 **此 Compose 项目专用 MySQL / Kafka 卷及缓存**，从空库重新启动。不要并行运行。完整测试需要系统 Chromium，可设 `CHROMIUM_PATH` 或先执行 `(cd web && npm ci && npx playwright install chromium)`。Testcontainers 还需要 Docker API 可访问。

```bash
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

验收类命令 test、check、eval、concurrency 各自在 `.run/$CLIMB_INSTANCE/acceptance/<运行号>/` 保存结果。命令会打印编号，`report.json` 列出每步 passed、failed、blocked 或 not_run。running 表示尚无最终结论。即使后续步骤通过，前面失败仍令整轮退出非零。浏览器与追踪记录见该目录下的 evidence，CAPTURE=1 启用原有采集检查。独立性能与故障实验仍写入实例的 evidence/performance 和 .run，同实例下一次实验可能覆盖这些文件，请先另存。实验后可用 `./demo up` 保留数据并退出故障注入模式。统一入口依赖当前 checkout 的 `.run`，不要同时从另一个目录启动同名 Compose 项目。端口冲突先检查 `./demo status`。

每个终端沿用相同的两个变量。实例名以小写字母开头，最多 16 位小写字母或数字。起始端口取 19000 至 49000 的整十数，保留连续 10 个。多个 checkout 要选不同端口段。启动器以实例和路径计算 Compose 项目名，检查容器、网络与卷标签，渲染 V1 的本机端口和脚本，构建、PID、进程日志均在实例目录。不要直接在根目录执行 compose、故障脚本或把实例目录移到别处复用。示例和 V1 历史文档若出现 1874x，须按实际实例换算。使用本机 Unix socket 的 Docker context，Mac 上先确认 `docker info`，如 Testcontainers 无法发现 Desktop，可按本机 context 设置 `export DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"`。

`mvn test` 执行单测，`mvn verify` 自动加入匹配 *IT 的四个真实 MySQL 测试套件。整栈入口先执行 package，再在同一构建上运行 Failsafe 的 integration-test 和 verify，随后执行离线回归、三端和恢复验证。不要在同一工作目录并行执行多个 Maven 构建。

仓库提供 [自托管 Jenkins 流水线](Jenkinsfile)，要求专用、可重建的 Linux 节点。未连接远程执行器。Spring Boot 默认使用 JUnit Jupiter 6.0.3，也可用 `mvn -Djunit-jupiter.version=5.14.3 test` 在 JUnit 5 上复跑领域测试。

## 工程入口

Vue 3 / TypeScript / Vite 19742 → Caddy 19749 → Java 21 / Spring Boot 4 / Security / MyBatis 19740 与 19744。Python FastAPI / Pydantic / LangGraph 19741。Compose 管理 MySQL 8.4 19743、Redis 7.4 19745 与 Apache Kafka 3.9.1 19746。平台可访问 `/api/platform/metrics` 和直连 Java 或网关的 `/actuator/prometheus`，需平台 Bearer。

- [架构和数据流](ARCHITECTURE.md) · [工程决策](ENGINEERING_DECISIONS.md) · [接口](CONTRACT.md) · [交易](COMMERCE.md) · [商城](MARKET.md)
- [助手实现与模型接入](AGENT_DESIGN.md) · [性能与原始数据](PERFORMANCE.md) · [缺陷记录](BUG_AND_EXPERIMENT_LOG.md)
- [面试学习](INTERVIEW_GUIDE.md) · [验收矩阵](ACCEPTANCE.md) · [进度](PROGRESS.md) · [三端交互](WEB.md) · [第二轮截图](evidence/screens)
