> 历史 V1.1.1 复现说明。当前 M5、16 GB、512 GB 与 V1.1.2 请使用 [M5 指南](MAC_M5_REPRODUCTION.md)。

# MacBook Air M3 24 GB 本地复现

这是一份按仓库脚本核对过的操作说明。实测机器为 Linux x86_64，尚无 M3 实机结果。目标是在调度相对稳定的机器上判断哪些超时仍能复现，并保留可比的原始数据。所有账号、支付和授权均在本地参考项目内模拟，默认离线，无需任何模型密钥。

## 一、一次性准备

用 macOS 原生 arm64 终端，避免 Rosetta 与 amd64 容器模拟。准备 Git、Homebrew 和 Apple Silicon 版 Docker Desktop。启动 Docker Desktop，建议先给其 Linux 虚拟机 4 核和 8 GB，记录实设值。两台 Java、Caddy、Vite、Python 和测试驱动运行在 macOS，只有 MySQL、Redis、Kafka 和 Testcontainers 在 Docker 内。这个设置不等于云端所有组件共享 4 核。接电、关闭低电量模式，避免睡眠，记录长跑前后是否明显发热或有内存压力。不同轮之间给无风扇机器相同的冷却条件。

下面使用默认 zsh，项目放在本地、无空格且不经云盘同步的目录。已安装对应版本的依赖可以跳过安装。若系统缺少命令行开发工具，先执行 `xcode-select --install`。Homebrew 使用官网的 Apple Silicon 安装方式。

```zsh
uname -m
brew install openjdk@21 maven node@22 python@3.12
# 仅在尚未安装 Docker Desktop 时执行下一行
brew install --cask docker-desktop
open -a Docker
```

等待 Desktop 显示引擎就绪。以下环境变量在新终端需要重新设置。先确保 `docker context show` 指向这台 Mac 的本机 Desktop，避免使用已有远程 Docker 设置。

```zsh
export JAVA_HOME="$(brew --prefix openjdk@21)/libexec/openjdk.jdk/Contents/Home"
export PATH="$JAVA_HOME/bin:$(brew --prefix node@22)/bin:$(brew --prefix python@3.12)/libexec/bin:$PATH"
export NO_PROXY="localhost,127.0.0.1,::1"
export no_proxy="$NO_PROXY"
docker context show
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker info --format '{{.ServerVersion}} {{.Architecture}}'
docker compose version
java -version
javac -version
mvn -v
node -p 'process.version + " " + process.arch'
python3 -c 'import sys,platform,venv;print(sys.version,platform.machine())'
```

预期 JDK 和 Maven 运行时均为 21、Maven 3.9 系列、Node 22.12+、Python 3.12，Docker Engine 25+，Compose 2.20.2+。仅使用 unix:// 本机 socket。若 CLI 可用但 Testcontainers 找不到 Docker，在确认上述本地地址后执行 `export DOCKER_HOST="$(docker context inspect --format '{{.Endpoints.docker.Host}}')"`。保留 Testcontainers 清理机制。若镜像拉取失败，先核对 Docker Desktop 网络和镜像架构。不要关闭迁移校验或跳过集成测试。

```zsh
git clone --single-branch --branch codex/backend-v1.1 https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
git status --short --branch
git rev-parse HEAD
git diff --exit-code bd78203 -- src assistant web tests experiments infra demo compose.yaml pom.xml evidence/agent
export CLIMB_INSTANCE=m3111a CLIMB_PORT_BASE=32740
export MAVEN_OPTS="-XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1"
export MAVEN_ARGS="-DargLine=-XX:TieredStopAtLevel=1"
export npm_config_prefer_offline=true PIP_DISABLE_PIP_VERSION_CHECK=1
(cd web && npm ci && npx playwright install chromium)
./demo doctor
```

最后一次差异检查应无输出。若后续分支已有新开发，可在独立副本用 `git switch --detach bd78203ead5d649251aafdd750028ee95f9a09f6` 固定当次验收版本。保留本文与本地汇总脚本另用。首次需要下载 Maven、PyPI、npm、Playwright、容器镜像和 Caddy。启动器按 Darwin arm64 选择 Caddy 2.10.2 并核对 SHA-512。若浏览器找不到，在同一终端设置 `export CHROMIUM_PATH="$(cd web && node -p 'require("playwright").chromium.executablePath()')"` 并检查该文件可执行。doctor 只显示 Chromium 搜索提示，浏览器实际可用性要看端到端命令。

## 二、先验证连通性

```zsh
./demo up
./demo status
curl -fsS http://127.0.0.1:32740/api/live
curl -fsS http://127.0.0.1:32744/api/health
curl -fsS -D - -o /dev/null 'http://127.0.0.1:32749/api/public/shops?size=5'
./demo down
```

三端入口为[岩友](http://127.0.0.1:32742/)、[商家](http://127.0.0.1:32742/merchant/)和[平台](http://127.0.0.1:32742/platform/)。确认固定北京时间 2026-06-10 10:00 与 offline。两次列表请求可比较 X-Instance，单次响应不证明平衡。下次启动会保留数据，以下带 --yes 的命令则会删除所选实例专属卷和模拟交易。实例目录关联路径和十个端口，勿移动后复用。备用演示可另设 `CLIMB_INSTANCE=m3111b CLIMB_PORT_BASE=33740`，同一时间只跑一个实例。

## 三、逐轮保存退出码和证据

先定义以下 zsh 函数。每轮保存最近命令前后时间、版本、原始输出和业务脚本结果，避免下次重建覆盖。原始目录在仓库外，权限仅限当前用户。日志可能包含本地凭据，分享前只提取白名单字段，勿公开整个 .run、日志、测试 XML、Docker 配置或浏览器网络请求。

```zsh
record_climbhub() {
  local label="$1" out base rc
  shift
  base="$PWD/.run/$CLIMB_INSTANCE"
  out="$HOME/ClimbHub-runs/$(date +%Y%m%d-%H%M%S)-$label"
  (umask 077 && mkdir -p "$HOME/ClimbHub-runs" && mkdir "$out") || return 1
  git rev-parse HEAD > "$out/head"
  date -u > "$out/start"
  "$@" 2>&1 | tee "$out/command.log"
  rc=${pipestatus[1]}
  print -r -- "$rc" > "$out/exit"
  date -u > "$out/end"
  mkdir "$out/logs"
  if [[ -d "$base/.run" ]]; then
    find "$base/.run" -maxdepth 1 -type f \( -name '*.log*' -o -name '*.json' \) -newer "$out/start" -exec cp {} "$out/logs/" \;
  fi
  if [[ -d "$base/evidence" ]]; then
    cp -R "$base/evidence" "$out/"
  fi
  print -r -- "exit=$rc  $out"
  return "$rc"
}
```

记录结果时，以当轮命令执行过的步骤和生成时间为准。已有的 evidence 子目录可能包含先前产物。可新建不同实例排除历史输出。若某条命令失败，保留退出码和上下文，核查是否已完成相应阶段，再决定何时进行下一条独立实验。

## 四、本地复测顺序

**P0 首先复核冷启动、助手和交易正确性**。全流程重建专用卷，包含迁移、Python、三端、并发、滚动和整栈重启。连续执行时标注每轮结果，不能拼接。单独 eval 只用于区分助手和其他组件的影响。

```zsh
record_climbhub doctor ./demo doctor
record_climbhub full1 env CAPTURE=1 ./demo test --yes
record_climbhub full2 env CAPTURE=1 ./demo test --yes
record_climbhub eval ./demo eval --yes
```

看 28 个 Java 单测、23 项真实 MySQL 集成、18 项驱动检查、56 个 Python 单测。核对两种策略 63 和 116 两套成绩、授权清理、同号重放、撤销与余额、两次重启后的原单和 13 表摘要。先查失败前件，再判断后续消息页或观测缺少交易是否是连带失败。重点记录首次列表预热耗时、公开 GET 首部前超时、失败题目是否在稳定主机重复出现。

**P0 复核两轮正式混合负载**。用相同的供电状态、Docker 配额和工具链，分别重建数据。不要在此期间运行备份、其他构建或压测。保持每段并发、思考时间、请求类型、断言和时限原样。

```zsh
unset CLIMB_SOAK_SECONDS
record_climbhub load1 ./demo soak --yes
python3 -B evidence/v1.1.1/local_summary.py ".run/$CLIMB_INSTANCE/evidence/performance/soak.json"
record_climbhub load2 ./demo soak --yes
python3 -B evidence/v1.1.1/local_summary.py ".run/$CLIMB_INSTANCE/evidence/performance/soak.json"
```

每次先由日志确认有四段并且结果文件为当轮新写入。重算时包含失败，检查有效吞吐、P99、最大值、>2/5/10/20 秒及 unknown 编号。若有未知写，用客户端 client 找 backend.log 或 backend2.log 的 lab-sample，再按 traceId 查 http 和 projection-committed，核对最终订单、卡、核销与回执。不要用新编号补单。local_summary 仅复算，不会代替原命令或数据库检查。

**P1 判断故障和锁竞争是否独立于主机**。以下为后续选择项，每次只运行一条。网关会暂停本项目的两个 JVM 并正常重启其中一个。faults 会真实中断本项目服务。等待恢复结束，切勿强行终止负责 SIGCONT 的实验子进程。

```zsh
record_climbhub faults ./demo faults --yes
record_climbhub gateway ./demo gateway --yes
record_climbhub contention ./demo contention --yes
record_climbhub levels ./demo levels --yes
python3 -B evidence/v1.1.1/local_summary.py ".run/$CLIMB_INSTANCE/evidence/performance/levels.json"
./demo down
```

Mac 没有 Linux pidfd，网关实验每次发信号前复核 PID 和完整命令。如归属检查失败，保留失败，勿手工向其他 JVM 发信号。用 gateway.json 比较 1.55、3.55 秒暂停和真实 7 秒单节点服务窗口，报告两侧成功样本与调度迟到。观察 contention 每档三轮的成交 TPS、错误、限流、普通购买受扰、入口与行锁等待。看 levels 何时 P95 超 3 秒、失败超过约 2% 或单池排队达到 4，再看恢复段，勿把闭环线程数解释为线上用户量。

**P2 重新判断环境因素**。macOS 无 Linux 的 /proc/stat 与 /sys/fs/cgroup，缺失值不计作零负载。可在活动监视器看 Java、Python 和 Docker Desktop 的 CPU、内存压力，用 `docker stats --no-stream` 另观察本实例容器。若采集额外剖析，独立留一轮并标注开销。比较请求时间线、GC/安全点、Hikari 获取和 MySQL 锁增量，避免把宿主应用与 Docker VM 的 CPU 核时混算。

- 如果跨组件同时超时和长时间采样空档消失，但同商品购买仍堵在 product，优先缩短锁内审计、回读和发卡路径，先核对事务、幂等和回滚不变量。
- 如果 Java 和数据库稳定而助手仍在固定场景超时，按只读子请求定位慢阶段，区分首部、工具总限时、候选确认和取消。检查每一轮是否有活跃授权残留。
- 如果 503 消失而长尾仍在，分别比较 Java 首部前、写响应、Caddy 上游和客户端读取。若同一问题稳定出现在两个独立环境，优先做最小复现。
- 只有在多轮同配置无未解释系统错误、核账一致、故障恢复和完整回归均有独立证据后，才重新评估是否冻结。Mac 单机通过仍不意味着生产容量或多机容灾已验证。
