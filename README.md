# ClimbHub Reference

本地运行的多商家攀岩参考系统。岩友找馆、咨询助手、抢票、收通知，商家在不同门店核销同一张卡，平台治理主体与内容。全部主体、坐标、权益、订单均为虚构，支付只模拟成功确认。项目由 AI 在独立参考仓库实现，用于演示、复现实验与源码学习。

**V2.1 攀岩助手** · [中文交付报告](V21_DELIVERY.md) · [改期与来源截图](V21_WEB.md) · [支付、求解和工具](V21_ENGINEERING.md) · [独立评测与本地推理](V21_EVALUATION.md) · [教材、引用与性能](V21_RAG.md) · [源码与面试](V21_INTERVIEW.md)

可以先试「杭州周三和周五晚上，安排两场捏点训练，只使用次数卡」。用 user1 登录并勾选票卡授权后，查看每一场的动作原文、预计余次和新增费用，再改为「只使用时间卡」与「优先使用时间卡」。服务默认离线，无需密钥。计划只读，资料不足与搜索未完成会单独说明。

![比较场馆和费用](evidence/v21/web/final/compare.png)

**V2 归档** · [交付报告](AGENT_V2_DELIVERY.md) · [图解架构](AGENT_V2_ARCHITECTURE.md) · [界面与截图](WEB_V2.md) · [知识检索](RAG_DESIGN.md) · [独立评测](AGENT_EVALUATION.md) · [源码与面试](AGENT_INTERVIEW_GUIDE.md)

ClimbHub Copilot 可以陪你从“为什么小脚点踩不稳”走到“这周哪几天、在哪面墙练、还需花多少钱”。在浏览器里可以展开教材原文、改一场训练、核对整周费用或停用个性化。所有主体和交易均为虚构。默认离线决策，真实查询本地 Java 和中文教材。已实测本地 BGE、成对精排和小规模 Qwen 工具决策，未调用外部生成服务。

![演示账号按次卡规划一周训练](evidence/v2/web/weekly.png)

**V1 归档** · [中文报告](ROUND3_DELIVERY.md) · [实测矩阵](ACCEPTANCE.md) · [三端截图](evidence/round3/screens) · [技术栈与源码](TECHNOLOGY.md) · [现场演示](DEMO_GUIDE.md)

## 从零启动

Linux 或 macOS 需要 JDK 21、Maven 3.9、Node.js 22.12+ 与 npm、Python 3.11/3.12（含 venv 和 pip）、curl、Docker 与支持 `--wait` 的 Compose v2。先运行 Docker Desktop 或 Docker Engine。首次下载依赖与 Caddy 2.10.2，需要访问 Maven Central、PyPI、npm、Docker Hub 和 GitHub Releases。Apple Silicon 选原生 arm64 工具链，建议为 Docker 分配 4 核、6 GB 以上。实测环境为 Linux x86_64，未实测 Mac。

```bash
git clone --branch codex/agent-v2 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
./demo doctor
./demo up
./demo status
```

`up` 构建并启动双实例，空库自动执行 Flyway。已有本项目数据会保留并迁移。`./demo logs` 看最近日志，`./demo down` 停止进程和容器并保留卷。应用和数据库只监听本机。Java 仅在启动器下开启演示身份。请勿公开部署，演示密码没有生产用途。

| 入口 | 初始演示身份 |
|---|---|
| [岩友](http://127.0.0.1:18742/) | 点「模拟登录」选 user1 林小满（已有乙馆次卡）或 user2 陆青（空票夹） |
| [商家](http://127.0.0.1:18742/merchant/) | owner1 管理甲、乙、丙，owner2 管理丁。shop1 至 shop4 仅限各自门店 |
| [平台](http://127.0.0.1:18742/platform/) | platform |

管理端点击演示账号填入初始密码 `Climb123!`。新开户或重置时只显示一次临时凭证，首次登录强制改密。各入口独立登录退出，可同时开三个标签页。

## 用三分钟走完一次改期

1. 打开 [Copilot](http://127.0.0.1:18742/#chat)，输入“稳定 V3，缓板上的小脚点总踩不稳，重点练什么？”。点引文可查看原文与适用边界。
2. 登录 user1，新建对话，勾选读卡授权，输入“稳定 V3，最近冲 V4，主要练脚法和静态平衡。周三、周五晚上和周末下午有空，帮我这周排两到三次，优先用现有次卡，额外总预算 100 元。”追问城市时回复“杭州”。
3. 初始数据可排三场，预计新增 0 元。把第三场改到周日下午，观察前两场和整周余次。到票夹检查原卡，规划不扣次。取消授权后再问，留意估价依据。
4. [评测看板](http://127.0.0.1:18742/arena.html) 可独立查看首次试验，具体失败案例见 [Arena 报告](AGENT_EVALUATION.md)。切换实验记录，比较本地模型首测和复测。原始数据见 [复测记录](evidence/v2/checks/local-retest)。

## V2.1 快速核对

完成首次启动后，从项目根目录执行。第一条只读已有档案，不访问服务。第二条调用真实 Python 执行循环，使用独立的合成业务数据。最后两条用 Chromium 分别检查正在运行的助手和 Arena。

```bash
.run/venv/bin/python -m evidence.v21.verify
.run/venv/bin/python -m assistant.arena21
npm --prefix web run e2e:v21
npm --prefix web run e2e:v21 -- --arena
```

本地模型服务启动后用 `CLIMBHUB_MODEL_MODE=local ./demo up`。执行 `./demo mcp-install` 后可以用 `CLIMBHUB_PUBLIC_TOOLS=mcp ./demo up` 切换公开查询。技能可用 `CLIMBHUB_SKILLS=off ./demo up` 关闭。变量可组合，单次启动有效。完整 Mac 和 Linux 复现操作见[交付报告第九节](V21_DELIVERY.md)。

## V2 可选能力与只读实验

在根目录按需运行。神经检索和 MCP 的依赖独立安装。Qwen 权重与服务都可省略。下列指令不重建交易数据。

```bash
./demo rag-build
./demo rag-query '小脚点经常打滑' -k 3
./demo rag-eval --lexical --split dev
./demo rag-models
./demo rag-build --neural
./demo rag-eval --split all
./demo agent-eval --split dev
./demo mcp-test
```

跨服务实验需要先启动默认时钟的演示库。评测会在 .run 下新建记录。核对历史 V2 归档用 `.run/venv/bin/python -m evidence.v2.verify`。其中检索部分可独立用 `python3 -m evidence.v2.rag.verify`，对话部分用 `.run/venv/bin/python -m assistant.arena.audit`。真实本地模型的下载、服务启动、用量和失败分析见 [模型与权限](AGENT_V2_ARCHITECTURE.md)。仓库不附带权重或密钥。V2 模型与长期偏好分别开关。

## 三端联动

1. 打开岩友端助手，采用示例问题。在甲馆给「晨光缓板」安排明天 14–18 点换线，再问一次。观察推荐从甲变为乙，展开轨迹核对依据。
2. user2 在商城买双馆特惠票。看订单、票夹和异步站内通知。owner1 切到乙馆按卡号核销，评价后再撤销。销售记在甲，到店记在乙。
3. 平台查看订单、审计和消息投递。用同品牌另一主体的 shop4 查询这张卡，验证主体隔离。完整路线见 [现场演示](DEMO_GUIDE.md)。

业务时间默认固定在北京时间 2026-06-10 10:00。可通过 `CLIMB_TIME=live ./demo up` 切换实时时钟，届时种子活动和卡可能已经过期。会话、授权、缓存与重试一直使用真实时钟。常规体验使用离线模型模拟器，读取真实本地 Java API，无需密钥。经授权且自行配置后，`./demo live` 单独验证真实模型，可能产生费用。该命令沿用 V1 模型探针。V2 批量入口为 `./demo agent-eval`，外部模式需要单独授权。

## 复现实验

下列命令均须显式传 `--yes`，会删除 **此 Compose 项目专用 MySQL / Kafka 卷及缓存**，从空库重新启动。不要并行运行。完整测试需要系统 Chromium，可设 `CHROMIUM_PATH` 或先执行 `(cd web && npm ci && npx playwright install chromium)`。Testcontainers 还需要 Docker API 可访问。

```bash
./demo v2-test --yes         # V2 浏览器、跨实例授权、换线、余次与偏好持久化
CAPTURE=1 ./demo test --yes  # Java、MockMvc、独立 MySQL、离线评测、Playwright、竞争与总账
./demo concurrency --yes     # 限购、回滚、双实例跨店竞争、滚动重启
./demo perf --yes            # SQL、抢购、消息、缓存与线程池
./demo faults --yes          # 中断本项目 Redis、Kafka 与 Java 进程，验证恢复
./demo eval --yes            # 离线规则、工具协议、多轮对照
./demo reset --yes           # 恢复初始演示
```

实验留存虚构订单供核对。复跑会更新当前副本的评测、截图或实验记录，建议用独立克隆保存新结果。实验后可用 `./demo up` 保留数据并退出故障注入模式。统一入口依赖当前 checkout 的 `.run`，不要同时从另一个目录启动同名 Compose 项目。端口冲突先检查 `./demo status`。

仓库提供 [自托管 Jenkins 流水线](Jenkinsfile)，要求专用、可重建的 Linux 节点。未连接远程执行器。Spring Boot 默认使用 JUnit Jupiter 6.0.3，也可用 `mvn -Djunit-jupiter.version=5.14.3 test` 在 JUnit 5 上复跑领域测试。

## 工程入口

Vue 3 / TypeScript / Vite 18742 → Caddy 18749 → Java 21 / Spring Boot 4 / Security / MyBatis 18740 与 18744。Python FastAPI / Pydantic 18741，V1 用 LangGraph，V2 用异步决策循环。Compose 管理 MySQL 8.4 18743、Redis 7.4 18745 与 Apache Kafka 3.9.1 18746。平台可访问 `/api/platform/metrics` 和直连 Java 或网关的 `/actuator/prometheus`，需平台 Bearer。

- [架构和数据流](ARCHITECTURE.md) · [工程决策](ENGINEERING_DECISIONS.md) · [接口](CONTRACT.md) · [交易](COMMERCE.md) · [商城](MARKET.md)
- [助手实现与模型接入](AGENT_DESIGN.md) · [性能与原始数据](PERFORMANCE.md) · [缺陷记录](BUG_AND_EXPERIMENT_LOG.md)
- [面试学习](INTERVIEW_GUIDE.md) · [验收矩阵](ACCEPTANCE.md) · [进度](PROGRESS.md) · [三端交互](WEB.md) · [第二轮截图](evidence/screens)
