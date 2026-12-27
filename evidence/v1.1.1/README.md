# V1.1.1 可复核记录

所有数据来自本仓库的本地实例、固定业务时钟和模拟交易。系统时间按 Unix 时间戳或带时区的日志记录，和模拟营业日无关。旧版长期实验仍在 [v1.1](../v1.1)。

- logs 保留命令、版本、时间、退出码和测试输出，去除敏感行、冗长 Spring 日志及过长的整行对象。JVM 的 java.json 提取自实际 Surefire 和 Failsafe XML。未完成阶段不会补齐。
- old 对应 8473a98 的原应用、网关、数据库、缓存和助手。首次 up 失败后补启缺少的进程，快进到仅变更驱动的 13bbfc6，doctor 渲染测试文件并安装 experiments/requirements.txt。CLIMB_SOAK_SECONDS=180 仅用于开发诊断。启动和结束记录分别见 baseup、basemore、baseline、basereconcile 和 basedown。初始入口为 up，Java 未开实验专用分段记录。
- gzip 为压缩后的原始 JSON 或逐行 JSON，可用 Python 标准库解压。客户端记录仅含随机关联编号、协议状态、阶段及时间等测量数据。Java http、Python guide 和 gateway-events 为字段白名单投影，排除请求头、正文、完整 URL 和凭证。Java traceId 对应客户端 trace 及 Python id，parentTrace 关联助手的只读子请求。spans 的 client 关联实验请求，不能作为身份使用。时长 ms，startUs 和 endUs 是 Unix 微秒，ts 为秒。gc 文件使用 UTC。
- hostSamples 的进程 CPU 累积时钟、内存页及线程列见 procUnits，容器只采主进程。旧驱动 rssBytes 实为整个 cgroup memory.current，新版已更名。old/baseline.stat 从第一阶段之前开始独立每秒采样，首列 Unix 微秒，后续为 /proc/stat 总 cpu 行的原始字段。times 为 Docker 最近五次探测的起止时间和退出码，只覆盖相应窗口。未对缺测区间插值。

用 `python3 evidence/v1.1.1/summarize.py` 重算，传入子目录名可限定单次实验，v1.1 表示历史长测。P 分位按原始样本升序后取向上取整的秩，包含失败。QPS 分母为各段实测时长之和，单类型也用全程时长。SQL、GC、命令数等累计值取首尾有效样本之差，滚动最大值可能包含开测前事件。单进程 CPU 份额换算为占用核数，主进程以外的容器命令和其余宿主活动未归因。缺失值不表示零。

gw 是初版网关对照的失败记录。after 是 8f52ee3 共用同一组容器和 Java 进程顺序进行的 21 组 quick 抢购、丢响应核销和 180 秒混合诊断。网关失败后已恢复为新配置。after/soak.json.gz 的总数仅针对该次新机构，afterledger 包括先前仍留存的模拟流水。quick 预热和 10 人组均不计入正式对照。该目录的 JVM 记录还包括网关阶段，分析时用 startUs、endUs、client 过滤。

gw2 为 de2eacf 复用开发实例、更新测试驱动后顺序执行的核销与网关重测。Java 和代理仍为 8f52ee3 的构建，未重建卷。两组策略完整事件在 gateway.json.gz，单独的 gateway-events 只保留最后一次启动的 Caddy 当前日志。目录内其他日志可能覆盖早先阶段，关联实验必须过滤时刻和请求编号。请勿累计重复归档里的相同业务流水。

core1 是首次编译失败，core2 为发现相同代码尚未修复时终止的任务，exit=241 后的输出来自正在结束的本实例 Compose 删除操作。core3 为修复后从 GitHub 获取的 afc93dc。original 为 63 题套件，round3 为 116 题套件，后者也含前者的题目。它们的成功数不能相加。日志中 doctor 后接对应轮次名。

cpu 目录保留 afc93dc 退出后在其独立实例做的 Linux 临时调度诊断。脚本按实验时路径和启动器验证进程身份，结束时恢复原 CPU 集合，未写入产品配置。每组约 20 秒，循环请求公开时钟、26 条摘要及单馆摘要，每次 socket 超时 2 秒。三次请求后等待 120 ms。raw 为路径序号、状态、耗时。笼统地说“分给程序的 CPU 越少越快”缺乏支持。两核组第一次 138/138，另两次 3/9 和 4/9，后者 /proc/stat 的 steal 增量占统计字段增量约 79% 和 77%。所有五个逻辑 CPU 组同样出现过 11/15 和 120/120。保留默认亲和性。CPU 配额本身始终是 4 核。

用 `python3 -B evidence/v1.1.1/windows.py v1.1 old after` 检查双节点同时被主动检查标记异常的时间。旧版失败阈值 1，用第一次失败到 host is up。新版失败阈值 3，每次恢复后重新分组，分别用恢复前最后一次失败和本组第三次失败作为起点，直到下一条 host is up。对两节点区间求交并裁到负载窗口。前后两值是两种估计，均依赖日志完整、探针计数和状态转换记录，无主机恢复事件的末段单独报缺失。旧版只保留了选出的网关日志，按其整个覆盖期估计。主动检查状态无法精确表示被动摘流、在途成功、等待重选或用户看到错误的时间。不要用首尾 503 时间差推算全程不可用时长。

重算相邻有效完成的最大间隔时合并所有请求类型，包含阶段转换。十秒桶按墙钟划分，桶内第一至最后一个有效样本用于计算 steal 和完成数，仅显示其中有 5 秒以上请求完成的桶，缺测不补零。助手按 trace 关联，旧版缺少子读和重试字段时不能据空计数推断没有尝试。

core4 和 core5 来自全新 bb3dabe 副本的两次完整命令。core4 在集成阶段后未通过单次网关就绪判断。core5 中的 gateway-events、http、guide 和本次 GC 日志保存于滚动重启之前，覆盖至启动额外核销驱动。之后启动器会覆盖同名日志。gc.log.0 等轮转文件可能来自前轮，须按照绝对时间过滤。persistence 记录整栈重启前逐表的行数与摘要，重启后的等值检查在日志。redeem-recovery 含额外核销场景的数据库观测。请检查每一套件是否确实执行到相应断言。

load1、load2 均由 c77a1b8 单分支 GitHub 副本运行，使用相同 verify111 与 30740–30749，重建所选实例数据。未设 CLIMB_SOAK_SECONDS。Docker 只保留最近五条健康检查的时间与退出码。events 保存项目投影日志中事件、订单、种类、节点、重复标志与脱敏编号。warnings 仅保留时间、来源、等级与异常类名，去掉异常正文和调用参数。用 `python3 -B evidence/v1.1.1/receipts.py load1` 按客户端编号查慢请求，取 Java traceId，再匹配两种 projection-committed 和数据库汇总。服务端提交不能改写客户端观测。没有找到日志也不足以推断交易未提交。

本轮构建环境统一采用 `MAVEN_OPTS="-XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1"`、`MAVEN_ARGS="-DargLine=-XX:TieredStopAtLevel=1"`，npm 优先使用本地缓存，pip 关闭版本探测。运行时 Java 参数另见 infra/supervisor.py。quota 和 period 必须成对相除，本环境不同采集时点出现过 400000/100000 和 800000/200000，均为 4 核。节流周期数不能直接当成节流秒数。

core6 开始为 c77a1b8 的完整流程。browser 仅保留浏览器版本、时钟、离线标志、步骤和截图尺寸。observed 保留订单到响应、审计和投影的关联，traces 为跨服务追踪，after 为前台核销脚本的数据库观测。core6 的 116 题在聊天 503 时中断，原评分程序没有生成整份 JSON。core6 的日志和独立套件可用于复核当轮已完成步骤，无法给出该次 116 题完整得分。

faults1 冷启失败，faults2 的助手故障检查完成后，coherence 开始前的服务健康断言失败。cold-threads 为第二次启动 30744 冷读超时后，在自有 JVM 通过 JDK Thread.print 提取的请求线程与状态，采到时工作线程已等待新任务，没有观察到当时的阻塞栈。不能用这份记录排除先前的等待。

以下独立命令直接调用本实例已渲染的原脚本，复用 faults2 的专属 LAB 栈和模拟时钟。依次为 redis1、kafka1、eval1、levels1、trade1、gwfinal、kafka2。每次启动前保留归属与健康检查，仍使用同一 Caddy 双节点和隔离数据。故障和实验使用新的夹具，结束后停用本次机构、保留流水。各命令后另跑 tests/reconcile.py，见同名加 ledger 的日志。eval1 是两策略 116 题的独立评测，没有用 measure 忽略失败。命令日志中的 inside 仅切换到该副本的 .run/verify111 目录，传入启动器的实例、固定时钟、端口、网关、离线与 LAB 环境，执行本实例虚拟环境的 Python。只读分析不需要它。独立重现应从 README 的 ./demo 入口使用新实例。

复用实例的脱敏服务端记录可能包括此前阶段。重启还会覆盖节点的本次日志。统计使用每个驱动单独写入的逐次样本。查日志时以 client、trace、绝对时间核实。不要重复累计重复归档的数据。trade1 的分位和准入表用 `python3 -B evidence/v1.1.1/hotspot.py` 重算，`*-summary.json.gz` 保留原驱动输出。

kafka2 完成且全库核账后额外运行 gccontrol1 和 gcserial1，分别是一次 300 秒 G1 与 Serial GC 单因素诊断。保存的 gc_trial.py 是仅供核验当时试验过程的程序，不由 demo 安装或执行。它需要已经确认归属的项目专用 LAB 栈，从相应实例根目录用其虚拟环境执行，固定 CLIMB_SOAK_SECONDS=300，入参依次为 g1、serial，每组后运行 tests/reconcile.py。使用本实例启动器检查 PID、以原 JVM 参数加显式 GC 选项重启两节点，核对 GC 日志首行。双节点的切换只作用在本次实验，后续标准命令重新构建默认实例。用户复现实测以 README 规定的独立标准命令为准。

faults3 是另一次全新的标准 ./demo faults --yes 命令，重建全部数据并恢复默认 JVM 配置。包含同一次运行的 assistant-faults.json、coherence.json、faults.json 和独立核账。退出 0，未与其他轮次拼接。所有历史失败均保留。

core8 为 c77a1b8 的补充整轮，core9 来自 bd78203 全新 GitHub 单分支克隆。整条命令分别退出 1，保留本次真实产生的文件。最后浏览器主流程未能产生 browser.json。proofdown 退出 0。若在 Mac 使用启动器生成原始 soak.json 或 levels.json，可直接用 local_summary.py 加一个文件路径离线复算，无需 Linux 主机计数。该脚本同样支持新版压缩 JSON。
