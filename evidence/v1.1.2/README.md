# V1.1.2 实验记录

在仓库根目录运行 `python3 -B evidence/v1.1.2/inspect_runs.py`。仅依赖标准库，读取本目录原始数值和分步报告，不连接实例，不推翻命令的退出码。也可传 `evidence/v1.1.2/focus` 等归档路径。用 `gzip -dc 文件.gz` 读取压缩 JSON、JSONL。历史样本及既有失败见 [V1.1.1](../v1.1.1/README.md)。

## 实例和样本

- 独立 Linux x86_64 工作区，finish112，32740–32749，虚构数据，离线模式，固定北京业务时钟 2026-06-10 10:00。命令外层用 UTC 时间，应用事件带时区。只读验证开发中的数据依赖后，完整命令单独重建该实例，不能跨目录拼接交易编号或累计订单。
- 保留 `logs/` 的终端记录、各轮报告和数据，压缩较长 JSON。命令首部的 SHA 是启动时的 HEAD，紧接的 git status 列出当时未提交的开发文件。因此早期构建不冒充干净提交的验证。启动时设置了 `MAVEN_OPTS="-XX:ActiveProcessorCount=2 -XX:TieredStopAtLevel=1"`、`MAVEN_ARGS="-DargLine=-XX:TieredStopAtLevel=1"`，npm 优先本机缓存，pip 关闭版本检查。依赖与版本见 [预检](logs/preflight.log)。
- 归档不是全量主机转储。控制台筛去凭证、长请求、部分框架日志和终端颜色。各轮目录按文件名平铺，节点 HTTP、消费与助手事件仅保留时间、路由、匿名关联号、状态、阶段和计时等诊断字段。没有放入会话、问答原文的在线采样、浏览器存储、环境变量转储或数据库卷。截屏及未过滤的运行目录只保留在专属本机。Java 统计来自相应 target 下 JUnit XML 的 suite 属性。完整流程从滚动前的快照取节点明细，之后的重启结果看控制台、报告和持久化核对。
- 每份 `host-*.jsonl` 是 6 个相邻约 5 秒的只读窗口。start/end 是 Linux /proc/stat 的 cpu 行前八列，依次为 user、nice、system、idle、iowait、irq、softirq、steal。各窗口差值加总再求 steal 占比。elapsed 是单调秒，memoryCurrent、memoryMax 与 diskFree 均为字节。setup 为开发期，before-test 采于定点检查中，full 采于完整命令开始的重建阶段。三次分别为 63.49%、45.29%、38.89%。不能外推为完整运行期均值。Docker stats 中三容器的内存读数近乎相同，可能共享记账，不能相加推算产品内存。CPU 配额等效 4 核，内存上限 16 GiB，可用磁盘预检 4.0 GiB。

## 开发过程和失败留档

| 日志 | 复核要点 |
|---|---|
| [driver-red](logs/driver-red.log) → [driver](logs/driver.log) | 初版新增驱动单测在构造 Checks 之后换 mock，绑定的 runner 没有替换，7 项中 1 项失败。按注入点修正测试后 7 项通过。临时目录中的退出 17、FAIL 和 BLOCKED 是主动模拟子进程出错，整套看 unittest 总结。 |
| [pyunit](logs/pyunit.log) → [pyfix](logs/pyfix.log) | 63 项中新增模拟等值对照失败 1 项，内存 ASGI 的首部也可能迟于 2 秒。只在新等值单测用可控时钟推进每次合成读取，另测超期、过期不发请求、取消和错误路径，专项 7 项通过。没有调整真实时限和冻结题。 |
| [java1](logs/java1.log)、[fast](logs/fast.log)、[fast2](logs/fast2.log) | Java 32 项。开发树最终快速驱动为 Python tests 22、experiments 11、Node 9。各轮有重复覆盖，不能加成独立用例。 |
| [dev](logs/dev.log)、[dev-probe](logs/dev-probe.log)、[up](logs/up.log) | 先真实启动 3 个中间件，保留 IDEA 启动口，再打包双 JVM 和前端。 |
| [observer](logs/observer.log)、[schema](logs/schema.log) | TLS 会话可观测锁，临时用户只授予所需 SELECT，退出后无探针临时用户。首行 9 来自对版本文本取 MAX，不能用作最新版本。按 installed_rank 排序实际有 18 条成功记录到 14.4，visits.member_id 为不可空隐藏列，并有联合索引。 |

## 独立定点检查

[focus](focus/report.json) 对应 [命令输出](logs/focus.log) 的 `20261227T145439Z-9896346efad8`。运行 `CAPTURE=1 ./demo check --yes` 前没有执行主旅程。准备及依赖加六项独立功能全部通过。这里的 java.json 是启动时打包的 32 项，check 本身不重新运行 Maven。

- [purchase-recovery](focus/purchase-recovery.json) 的每个数据库快照，复算依次打印订单、已售、卡、会员和事件。丢回复和提交前超时的 http 都是 null，不能算按时成功。独立驱动结束的 5 单属于新建测试商家。整栈 [总账](logs/focus.log) 的 14 单还包含种子及其他检查。
- [关页恢复](focus/payment.json)、[事件](focus/events.json)、[前台步骤](focus/checks.json) 和 [数据库复核](focus/after.json) 使用同轮实栈。3 次丢响应后均由另一 JVM 按原编号恢复。浏览器上保留 13 次逐步核对。
- 助手 9 轮中 ok 6、clarify 2、denied 1。按 (parentTrace, readId, traceId) 将 Python 和 Java 关联，15/15 次成功读取匹配。Java HTTP 200、Python 状态和用户端断言分列理解。

## 完整功能命令

`f9168dd` 执行 `CAPTURE=1 ./demo test --yes`。命令 UTC 14:59:34–15:38:03，编号 `20261227T145938Z-09dda25119f3`。[控制台](logs/core.log) 退出 1。[分步结果](core/report.json) 41 个步骤，36 通过、4 失败、1 阻塞、0 未执行。部分脚本在内部断点之后未执行的子场景不能算作通过。目录只包含本次产生的文件。原始测试出于负面覆盖也会打印预期错误，不应对全文以 FAIL 字符串直接计数。

| 材料 | 说明 |
|---|---|
| [启动](core/startup.json)、[JUnit 汇总](core/java.json) | 实例空库初始化、另一个 JVM validate，32 个单元和 24 个 IT。失败、错误与跳过都是零。 |
| [原始题](core/original.json.gz)、[扩展题](core/round3.json.gz) | 主策略独立 63/63、63/63。baseline 是对照 26/57。扩展 dynamic 115/116，full 116/116。对照分母不同，不替换主策略。consent、context 单列。 |
| [助手](core/guide.jsonl.gz)、[节点](core/http.jsonl.gz)、[指标](core/metrics.json.gz) | 滚动前 729 条助手记录，含正常、澄清、拒绝和超时。1,204 个子读，1,203 次成功全部按三项关联匹配，另一次取消对应 Java 408。节点 HTTP 日志选择写入和错误请求，普通成功 GET 不一定被记录。两个 GC 文件取各自第一次进程完整日志，时间为 UTC。 |
| [主流程中断](core/browser-failed.json.gz)、[商品](core/checks.json)、[事件](core/events.json)、[关页恢复](core/payment.json)、[同价改权益](core/revision.json) | 主流程不是成功样本。独立脚本继续校验，缺少订单的 purchase-trace 仅标阻塞。跨店和问答见 cross-store-trace、guide-trace。 |
| [普通购买](core/purchase-recovery.json)、[核销恢复](core/redeem-recovery.json)、[消息投影日志](core/events.jsonl.gz)、[重启前有序摘要](core/persistence.json) | 购买读超时实测 250.784 ms。核销恢复是独立 API 回归，不能替代浏览器步骤。重启核对依据控制台与 persistence 步骤。汇总数是全库时点值，存在种子单和回滚造成的自增键空洞。 |

## 失败后的定点检查

- [原 Python 用例](logs/pycase.log) 在同一渲染副本用 `.run/venv/bin/python -B -m unittest -v assistant.test_runtime.Protocol.test_bounded_retry_and_result_limit` 原样单跑，通过。完整验收中的失败仍保留。
- [商家切换](logs/merchant.log) 在 Chromium 用 shop1 登录到限时抢购，退出，手填种子 owner1 重新登录，确认人员授权和门店选择后退出。原 14 秒点击限时，登录点击 719 ms。它没有覆盖新建主体改密后的完整上下文。
- [首次探针](logs/visit.log) 假定第 6 笔已撤销，内连接无行。扩大查询后 [临时 SQL 笔误](logs/visit-detail.log) 重复 LEFT，修正后 [逐笔复核](logs/visit-final.log)。对照 visits、reversals、redemption_attempts，以演示负责人身份在两节点 GET 原编号。没有重新核销或撤销历史流水。两节点都证实卡 6 的第 5 笔已撤销、第 6 笔仍有效。查询前后余额均为 2、有效 3、累计 4、不同编号 4。总数正确也可能撤错对象。
- [定位器回归](logs/selector.log) 将旧 DOM 的卡号 6 和流水 5、60 放在同一张表，重现旧定位器误命中并验证新定位器等到正确行。仓库安装前端依赖和 Chromium 后在 web 目录执行 `node --test desk-visit.test.mjs browser-lab.test.mjs payment-recovery.test.mjs`。10 项通过。此用例使用 Chromium 与合成表格，真实核销另计。
- [真实 desk 补测](deskfix/report.json) 与 [输出](logs/deskfix.log) 对应 `20261227T154011Z-41da82d51e8c`，提交 `5ac2598`。采用同一重启后的双节点栈，生成新编号，确保离线与三处固定时钟一致，仅用实例 venv 执行 tests/desk.py，再运行 tests/reconcile.py。desk-regression 是这次定点记录的名称，不是新增启动命令。原有 13 个 [检查点](deskfix/after.json) 全过，卡 48 的撤销目标为流水 29。核账为 49 单、49 卡、33 到店、16 撤销、96 事件及回执、48 通知。未重新执行主流程和冻结集。用户复现可从干净双节点的 `CAPTURE=1 ./demo check --yes` 开始。

## 本地开发入口与停止

- 在 Linux 使用 `./demo single --assistant` 切换轻量模式，[启动](logs/single.log)和[实测探针](logs/single-probe.log)均退出 0。监听端口只有 Java、Python 与 3 个中间件。检查 /health、/api/health、公开查询和离线 /api/chat，得到 ok 和 1 号场馆。用相同专属库执行 [M5 指南](../../MAC_M5_REPRODUCTION.md) 的 DataGrip SQL 及[合流方案](../../V2.1_INTEGRATION_PLAN.md)的关联检查，取样 12 行，异常 0。探针使用命令行 SQL，未验证 DataGrip UI。启动打包会重复单元测试，不另计数量。
- [停止前临时账号数](logs/clean-observer.log)为 0。[down](logs/down.log) 与[停止复查](logs/stopped.log) 退出 0。Kafka 容器在显式停止后状态 143，MySQL 和 Redis 为 0。10 个端口均拒绝连接，无运行中的实例或集成测试容器。保留本地数据卷。
- `.run/work112` 是本次控制台包装和诊断探针的本机工作目录，不是发布入口。复现用根启动器、[M5 指南](../../MAC_M5_REPRODUCTION.md)和上面的测试命令。日志中指向本机的临时路径只用于溯源。
