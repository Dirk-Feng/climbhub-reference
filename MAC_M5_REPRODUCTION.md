# Mac M5 · 16 GB · 512 GB 本地指南

目标是用同一份源码调试一个请求，再用隔离的双节点验证。V2.2 实测机为 Linux x86_64。以下 Mac 数字是起步建议，尚无 Apple Silicon 测量。旧 [M3 假设](MAC_M3_REPRODUCTION.md) 只适用于查阅历史。

## 1. 安装与检查

在原生 arm64 终端使用 zsh，工作目录选本机、无空格、无云盘同步的路径。需要 Git、Homebrew、Docker Desktop、IDEA 和 DataGrip。已有对应版本可跳过安装。首次构建需访问 GitHub Releases、Maven Central、npm、PyPI、Docker Hub。

```zsh
uname -m
brew install openjdk@21 maven node@22 python@3.12
open -a Docker
# 等待 Docker Desktop 就绪。在每个新终端恢复环境
export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"
export PATH="$JAVA_HOME/bin:$(brew --prefix node@22)/bin:$(brew --prefix python@3.12)/libexec/bin:$PATH"
export NO_PROXY="localhost,127.0.0.1,::1" no_proxy="localhost,127.0.0.1,::1"
unset DOCKER_HOST DOCKER_CONTEXT
docker context show
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker info --format '{{.ServerVersion}} {{.Architecture}}'
docker compose version
java -version
javac -version
mvn -v
node -p 'process.version + " " + process.arch'
python3 -c 'import sys,platform,venv; print(sys.version,platform.machine())'
df -h .
docker system df
```

预期 JDK 与 Maven 使用的 Java 都为 21、Maven 3.9、Node 22.12+、Python 3.11/3.12、Docker Engine 25+、Compose 2.20.2+。仅使用本机 Desktop 的 unix socket。若 Testcontainers 无法发现引擎，先确认上一段输出是本机 unix 地址，再在终端设置 `export DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"`。不要改用远程 Docker。MySQL、Redis、Kafka 在虚拟机内，Java、助手、Caddy、Node 和浏览器在 macOS 上。

- 日常建议先给 Docker Desktop 3–4 核、4 GB 内存。完整测试可试 4 核、5–6 GB，额外 Testcontainers 仅启动一台临时 MySQL，内有八个独立业务测试库。关闭额外项目、模拟器和多余 IDE。系统已出现黄色内存压力或持续 swap 时不做容量判断。
- 启动器的 Java 默认单进程堆 256–512 MiB、ActiveProcessorCount=2、分层编译到 C1；Kafka 堆 256–512 MiB，Redis maxmemory 128 MiB。这些是配置值，进程还使用直接内存、元空间、代码缓存和线程栈。双 JVM 的实际 RSS 和整机峰值须另测。IDEA 调试可先用相同 JVM 参数。
- 建议留 25–35 GB 可用空间给镜像、依赖、卷、浏览器和证据。用 `du -sh .run/*`、`docker system df`、活动监视器、`memory_pressure` 与 `sysctl vm.swapusage` 记录使用量。不要全局 prune。压力测试接电、关闭低电量模式，停掉断点和 profiler，记录热状态、其他进程及 Docker 配额。

## 2. 固定源码和端口

```zsh
git clone --single-branch --branch codex/integration-v2.2 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
git rev-parse HEAD
git status --short --branch
export CLIMB_INSTANCE=m5dev CLIMB_PORT_BASE=33740 CLIMBHUB_MODEL_MODE=offline
./demo doctor
```

在已有副本可直接从 git 状态检查开始。请对照 [交付报告](V2_2_DELIVERY.md) 的 SHA。入口绑定 127.0.0.1，端口基数为 19000–49000 的整十数，同一实例不可换端口或移动目录。下表以 m5dev 为例，若换实例，要按同一偏移换全部地址。实例名限小写字母开头的 1–16 个小写字母或数字。

| 偏移 | 用途 |
|---|---|
| +0、+4 | 两个 Java 服务 33740、33744 |
| +1、+2、+9 | Python 33741、Web 33742、Caddy 33749 |
| +3、+5、+6 | MySQL 33743、Redis 33745、Kafka 33746 |

### 轻量模式与 IDEA

任选一种启动方式。三项中间件都是真实服务，固定业务时刻为北京时间 2026-06-10 10 点。普通登录、核销、购买、Outbox 和消费保留，未启动助手时请预期问答不可用。不要直接在仓库根目录用默认端口运行未渲染应用。

```zsh
./demo dev               # 仅中间件，IDEA 手动启动 Java
# 或 ./demo dev --assistant     # 再加离线助手，等 IDEA 启动后才能查询
# 或 ./demo single              # 启动器打包并托管一个 JVM
# 或 ./demo single --assistant  # 单 JVM 加离线助手
```

IDEA 打开根 pom.xml，Project SDK 和 Maven Runner 均选 arm64 JDK 21。Application 的 main class 填 `hub.Reference`，工作目录为项目根。**复制当前 dev 输出的 Program arguments 整行**，含渲染后的 application.properties 绝对 URI、演示登录、助手端口、实例和关闭 LAB。环境变量设置 CLIMB_INSTANCE=m5dev 与 CLIMBHUB_MODEL_MODE=offline。移除个人 SPRING_*、数据库覆盖、模型及代理密钥，不加载其他项目 .env。VM options 可用 `-Xms256m -Xmx512m -XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1`。启动后用下列命令检查服务状态。

```zsh
./demo status
curl -fsS http://127.0.0.1:33740/api/health
curl -fsS 'http://127.0.0.1:33740/api/public/shops?size=1'
curl -fsS http://127.0.0.1:33741/health   # 仅启用了助手时
```

dev 的 status 退出码表示托管组件健康，IDEA 端口单列。断点优先选 OrderSubmission.ordinary、CommerceCheckout.issue、CommerceRedeem.decide、EventStore.apply、GuideBridge.prepare。单步调试选择 Suspend Thread，避免把全部 Kafka 与 HTTP 线程暂停。不要把断点期间的延迟当作性能样本。IDEA 自启服务先在 IDE 停止，再执行 `./demo down`。切换实例前检查端口，例如 `lsof -nP -iTCP:33740 -sTCP:LISTEN`。

### DataGrip

新建专用 MySQL 8 数据源。Host 填 127.0.0.1，端口 33743，数据库 ch11_m5dev，用户 reference_app，本地演示密码 `ref-local-only`。先设为只读，不用 root。仅本机演示可配置 `sslMode=DISABLED`、`allowPublicKeyRetrieval=true`，会话时区设 Asia/Shanghai。切换实例同时换库名和端口。手动运行 SQL 前先核库。

```sql
SELECT DATABASE(), @@session.time_zone, @@transaction_isolation;
SELECT version,success FROM flyway_schema_history ORDER BY installed_rank;
SELECT o.id,o.shop_id,c.id AS card,c.remaining,e.kind,e.status,r.instance
FROM orders o JOIN cards c ON c.order_id=o.id
LEFT JOIN sale_events e ON e.order_id=o.id
LEFT JOIN event_receipts r ON r.event_id=e.id
ORDER BY o.id DESC,e.id LIMIT 12;
```

首次 dev 只有容器，需 Java 首次启动并完成 Flyway 才有业务表。DataGrip 连接自身的隔离级别与应用 Hikari 未必相同。核对时提交或结束旧快照，避免长事务干扰 DDL。第 1 单为早于 Outbox 的种子单。

## 3. 完整业务体验与定点验证

```zsh
# 先停止 IDEA 中的进程和轻量实例
./demo down
./demo up
./demo status
curl -fsS http://127.0.0.1:33749/api/health
```

打开 [岩友](http://127.0.0.1:33742/)、[商家](http://127.0.0.1:33742/merchant/)、[平台](http://127.0.0.1:33742/platform/)。入口互相隔离。岩友选择 user2，买云栖馆跨店卡并记订单号；商家 owner1 切江湾馆核销、按原请求恢复、撤销并核余额；平台 platform 按订单看 NOTICE、REPORT、消费节点和日报。shop4 无权使用该卡。管理端种子密码 `Climb123!`。user1 有江湾馆次数卡，可试授权、撤权和换线后重新找馆。参见 [演示流程](DEMO_GUIDE.md)。

为验证预留**另一套**干净实例。定点命令写入虚构数据，保留之前数据，要求默认种子权益、固定业务时钟和双节点。应在全新 up 后或显式重建后执行一次，避免手动操作改变种子条件。它不运行主浏览器旅程、抢购矩阵或长测。

```zsh
./demo down
export CLIMB_INSTANCE=m5verify CLIMB_PORT_BASE=34740
(cd web && npm ci && npx playwright install chromium)
./demo doctor
./demo up
CAPTURE=1 ./demo check --yes
./demo logs
./demo down
```

安装 Playwright 后，在仓库根目录可先执行 `(cd web && node --test desk-visit.test.mjs browser-lab.test.mjs payment-recovery.test.mjs)` 检查定位器同号碰撞、失败隔离和未决支付。首次 up 后，若需独立复核整轮失败的 Python 用例，可运行 `(cd ".run/$CLIMB_INSTANCE" && .run/venv/bin/python -B -m unittest -v assistant.test_runtime.Protocol.test_bounded_retry assistant.test_runtime.Protocol.test_result_limit assistant.test_runtime.Protocol.test_read_timeout_is_reported_by_tool)`。此测试使用内存 MockTransport，不依赖模型或真实网络。

也可用 `export CHROMIUM_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"` 指定本机浏览器。定点验证会检查普通订单恢复、关闭标签后重新登录、独立消息与商品页、前台核销及总账。报告取自当前命令打印的运行号。步骤状态与失败退出码均应保留。

## 4. 完整验收和独立实验

以下命令会**清空所选项目的 MySQL 和 Kafka 专属卷及 Redis 数据**。先确认实例、端口与 `.run/$CLIMB_INSTANCE/instance.json`，关闭所有外接写端。首次验收需要浏览器和可访问 Docker 的 Testcontainers。不要并行运行。以下包装记录真实退出码。

```zsh
export CLIMB_INSTANCE=m5verify CLIMB_PORT_BASE=34740
export MAVEN_OPTS="-XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1"
export MAVEN_ARGS="-DargLine=-XX:TieredStopAtLevel=1"
out=".run/m5-log-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"
git rev-parse HEAD > "$out/commit"
CAPTURE=1 ./demo test --yes > "$out/command.log" 2>&1
rc=$?
printf '%s\n' "$rc" > "$out/exit"
tail -25 "$out/command.log"
base=".run/$CLIMB_INSTANCE/acceptance"
id=$(cat "$base/latest")
cat "$base/$id/report.json"
./demo down
```

若在启动器创建编号前已失败，以命令日志为准，不得取旧 latest 补数。先比对日志中的 id 和文件夹。每轮子目录保留 JSON、截图、重启前日志和检查点。原始节点日志仅留本机，分享前移除令牌、会话、授权、个人字段与输入。JUnit 在实例的 target/surefire-reports 与 failsafe-reports，下一次 clean 前另存。

- **P0** 先用定点命令核对 lost、timeout_before_commit、晚提交、原号复查、独立新单与回滚，再做完整命令。用 `report.json` 区分 failed 和 blocked。对齐 Java readId 与 Python headersMs、phase、overrunMs 和浏览器终帧。相同失败在低压力环境仍出现就优先查代码。
- **P1** 若有条件，另开实例做一次原始 `./demo soak --yes`，不要设置 CLIMB_SOAK_SECONDS，保留 900 秒标准。记录活动监视器、内存压力、swap、Docker stats、Hikari 等待、锁等待、GC 与网关时间线。Mac 没有与来宾 Linux /proc/stat 完全相同的 steal 口径，不能填零代替。比较客户端结果和服务端核账，查哪些事务仍越过 30 秒。
- **P2** 需要验证恢复或容量边界时分别选择 `./demo faults --yes`、`./demo levels --yes` 或 `./demo gateway --yes`。先保存该实例 evidence/performance、.run 日志，再重建下一项。无需默认重跑全部实验。结束 `./demo down` 保留卷，确需清空并恢复初始演示才用 `./demo reset --yes`，它会重新启动服务。每次切换实例前都要对原实例执行 down。

## V2.2 在 16 GB 机器上的验证顺序

上文容量实验保留为选修。本版优先看功能，勿在运行模型时同时启动完整验收。磁盘按一份源码、依赖、浏览器与容器预算约 8–15 GB，建议预留 25–35 GB 给 Docker 虚拟磁盘增长、日志和第二套测试数据。可选小模型另留 1–3 GB 给权重与运行库。以上均为估计。多个实例各自安装前端、Python 与 Caddy，重用 Docker 镜像和 Maven 缓存。

1. 在 m5dev 用 DataGrip 执行上述只读 SQL，IDEA 单线程断点从 `GuideBridge.invoke` 走到 `GuideAccess.begin`。断点过久会自然触发时限，建议用条件断点配合日志。再启动完整模式，在 33742 的 `/#chat` 与 `/arena.html` 核实中文显示、训练改期和历史评测切换。
2. 在干净的 m5verify 上先用 `./demo up`，再用 `./demo mcp-test`、`./demo rag-eval --lexical`、`./demo agent-eval21`。用 `./demo recovery --yes` 短暂替换本实例 Python 做真实 408，接着 `./demo linkage --yes` 模拟停机并用新买的次卡做跨店验证。后者写入订单，要求 user2 空票夹。勿在日常数据上执行。
3. 另择时间对测试实例运行 `CAPTURE=1 ./demo v2-test --yes` 和上文完整后端验收，两者都重建卷。检查 Docker Desktop 的 Testcontainers socket、本机 Chromium 权限、arm64 Caddy 和 Flyway 报告。最后 `./demo down`。记录内存压力、交换空间、网关延迟与主机温度，Linux 结果不能替代这些检查。
4. 模型实验使用相同实例目录。启动器把原说明中的 `.run/models` 和 `.run/rag` 分别移到 `.run/$CLIMB_INSTANCE/.run/models` 与 `.run/$CLIMB_INSTANCE/.run/rag`。默认无需任何权重。安装前审查 [模型说明](AGENT_V2_ARCHITECTURE.md) 与 [BGE 校验](assistant/rag/neural.py)，原有下载器使用社区分发，非官方直连，本轮未调用。已有经核验的 ONNX 文件时在实例虚拟环境安装 `assistant/rag/requirements.txt`，再用 `./demo rag-build --neural --rebuild`。用 `./demo rag-query '缓板脚法' --method hybrid` 查混合排序，换成 `rerank` 用项目训练的轻量精排，换成 `lexical` 无需神经模型。
5. 可用单独的 llama-server 加载本地 Qwen GGUF，绑定 127.0.0.1，端口为基数加 8，m5dev 为 33748。建议先用一个上下文、4096 tokens、两个线程。运行 `./demo local-model` 做单问探针，或 `CLIMBHUB_MODEL_MODE=local ./demo up` 让 V2 使用本地工具决策。保留 30 秒桥接上限，超时须查轨迹，长推理优先用独立 CLI。MCP 先 `./demo mcp-install` 再 `CLIMBHUB_PUBLIC_TOOLS=mcp ./demo up`，只有公开工具经 stdio。离线验收强制直连。
6. 外部模型另行授权后，进程环境需有 CLIMBHUB_MODEL_URL（完整 HTTPS Chat Completions 路径）、CLIMBHUB_MODEL_NAME、CLIMBHUB_MODEL_KEY。仅显式 `CLIMBHUB_MODEL_MODE=live CLIMBHUB_CONFIRM_PROVIDER=yes ./demo up` 才为 Web 启用外部生成。V2 CLI 另需 `--mode live --confirm-provider`。该模式可能产生费用及外发问题文本，只用虚构内容，凭证不得写入项目。离线模式直接 `./demo up`，测试时取消供应商环境变量。
