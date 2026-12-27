# V1.1 验收与复现

## 边界与复现方式

[环境](evidence/v1.1/logs/environment.txt) 为同机 Linux，CPU 配额 4 核，内存上限 16 GiB，Docker vfs。初次验收只克隆本任务分支，从 267463d 创建 check11，端口 19740–19749。独立复核后再从 8b05f71 新建 final11 克隆，端口 21740–21749。下方步骤可自选空闲端口段和实例名。未连接远端 CI、真实模型或支付。固定业务时钟为 2026-06-10 10:00 北京时间，资源与故障耗时使用真实时钟。详见 [README](README.md)。建议空闲机器串行运行，准备首次拉取依赖、MySQL 镜像和 Chromium 的时间。

```bash
export CLIMB_INSTANCE=check11 CLIMB_PORT_BASE=19740
./demo doctor
CAPTURE=1 ./demo test --yes
./demo status
# 先保留 .run/check11 下的 evidence 和 .run 实验结果
./demo perf --yes
./demo faults --yes
./demo soak --yes
./demo down
```

使用独立副本和新实例。每个 --yes 会重建该实例卷。并行运行同一个实例会被启动锁拒绝。实验数据库为 ch11_check11_perf。错误时先看 `.run/check11/.run` 下进程日志，分享前必须剔除凭据和无关身份信息。Testcontainers 使用一次性随机端口 MySQL，分别建立 CHECKOUT_it、UPGRADE_it、MESSAGING_it、SECURITY_it，与演示库无公共表。Maven 默认 test 不包括 IT，verify 在 Failsafe 运行 *IT，未发现测试会失败。整栈命令已包括这两个层次，无需事后再手工筛选类名。

## 初次验收的证据索引

| 检查 | 实际观察 | 核对入口 |
|---|---|---|
| V1 复现 | 未决 409/404/409、同版写两次成功、容量越界、旧 PTTL 探针失败 | [基线说明](evidence/v1.1/baseline/README.md) |
| 空库、升级和回滚 | 1 至 14、14.1 至 14.4 共 18 个版本，第二实例无迁移。V6 升级，V14 带旧核销、撤销、同城异名和卡券范围升级；二次 migrate 为 0 | [空库历史](evidence/v1.1/logs/empty-migrations.txt) · [测试方法清单](evidence/v1.1/logs/java-suites.json) |
| Java | Surefire 21/21，Failsafe 19/19（5 交易、1 升级、7 消息、6 安全），跳过 0 | [CheckoutIT](src/test/java/hub/CheckoutIT.java) · [MessagingIT](src/test/java/hub/messaging/MessagingIT.java) · [SecurityIT](src/test/java/hub/SecurityIT.java) |
| Python 与授权 | 46 项单测，真实本地 HTTP smoke、换线重查、授权与撤权、上下文、下架过滤。原集 full / dynamic 各 63/63，早期 baseline 26/57；扩展两策略各 116/116，每种实际 212 轮 | [原集](evidence/v1.1/logs/agent-63.json) · [冻结扩展](evidence/v1.1/logs/agent-116.json) |
| 三端 | 主流程 257 条请求。模拟购买丢回包后获得原订单。多门店与不同主体分别校验。前台与移动端分开浏览器上下文 | [主流程](evidence/v1.1/browser/browser.json) · [移动端](evidence/v1.1/screens/explore-mobile.png) · [多轮与页面](evidence/v1.1/browser/checks.json) |
| 排班、治理 | 两个 JVM 同版 200 和 409，版本 7 到 8，旧写审计未增加。墙区、闭馆、模板、特殊日和删除均验证，17 段延续覆盖后为 1 段。开户、店长换任、旧会话失效、主体停用和逐级恢复 | [冲突保留输入](evidence/v1.1/screens/schedule-conflict.png) · [治理断言](tests/governance.py) |
| 商品与报价 | 同价减少次数、期限和门店，旧表单与购买均 409，重读条款销量仍为 0。撤销后评价无效，激活时间重算。存量卡范围不随现售范围变动 | [请求结果](evidence/v1.1/browser/revision.json) · [消费者](evidence/v1.1/screens/revision-shopper.png) · [商家](evidence/v1.1/screens/revision-merchant.png) |
| 平台消息 | 旧 SQL 在 111 条新消息后漏掉待办，服务端筛选可找到。过期失败不得改写新 SENT、DEAD 或 DONE，回执失败可重试。模拟损坏、积压与并发增量在 MySQL 上核账。真实页面核对重建前后 3 单 397 元 | [过滤与重建](evidence/v1.1/browser/events.json) · [运行界面](evidence/v1.1/screens/event-filters.png) |

### 怎样读前台证据

[13 个检查点](evidence/v1.1/browser/desk.json) 每行是在 Playwright 继续前由独立 MySQL 连接核对的 **剩余、有效到店、历史到店、去重请求**。主卡和另一张重号卡分开检查。登录使用本地演示身份，登录口令和令牌没有归档。

- [重号确认](evidence/v1.1/screens/collision.png) 与 [回包丢失](evidence/v1.1/screens/recovery.png)。同号两次都等卡锁，GET 暂时为 404，释放后余额从 2 到 1，历史流水从 4 到 5。
- [明确拒绝](evidence/v1.1/screens/rejected.png) 后可原号合法重试，也可[主动取消](evidence/v1.1/screens/cancelled.png)。另一店撤销并恢复余额后原取消号仍不可扣，重复取消不产生第二条取消审计。最后两步的 balance 仍记录主卡 #6。拒绝丢包发生在另购卡 #8，tests/desk.py 另查该卡从 [0,1,1,1] 到 [1,0,1,1] 并断言激活时间清空。
- tests/desk.py 另开两组独立请求，持有 InnoDB 行锁并查 data_locks，分别排队核销和取消。取消先得到 CANCELLED，最终 [5,0,0,0]。核销先得到 SUCCEEDED，取消返回原流水，另行撤销后 [5,0,1,1]。同号不同参数、错店、错人和重复撤销分别拒绝。

## 测试调整与未掩盖的失败

首次环境没有完整 JDK 和 Maven。首次同时拉镜像、启动多套 MySQL 超时，隔离成一个 Testcontainers 服务器和四个库后串行验证。早期并发构建共享 target 的失败不作业务证据。首次 153f1e9 冷机断流单测在首字节前超时，见 [摘录](evidence/v1.1/logs/first-attempt.txt)。只调整测试内的请求预算，仍要求模拟服务在 5 秒内发出首字节，连接保持不完整直至 503，确认没有写记忆且释放授权。实际服务默认 30 秒。

相对 757559f，商品和排班的合法旧测试先附上读取的版本，额外添加版本缺失、陈旧和重放测试。摘要与详情不再全文相等，回归逐字段比对公共投影，严格检查差集和详情完整目录。卡与历史改从独立端点读取，保留余额、资格和可见性断言。限流检测改为直接访问同实例 Redis，维持 0 < PTTL ≤ 1000。冻结 cases.py、challenge.py、evaluate.py、round3.py 没有源码改动，启动时只渲染本机地址。不会把早期策略负例移出其适用范围。

## 竞争与追踪

在两个 Java 进程上，100 个不同买家争 10 件结果为 10 成交、90 售罄。相同买家 50 个请求为 1 成交、49 限购。同号 50 个请求为 1 成交、49 重放。Redis 实际 Lua 299+2 的结果是 1 成交、1 限流，窗口到期后可重试。两店竞争同卡最后一次返回 200 和 409，原店撤销后失败方使用原号可核销。测试注入范围外键错误后，另一个 JVM 使用同号成功。见 [三条实时关联记录](OBSERVABILITY.md#从-267463d-干净克隆截取的三条链路)。

## 267463d 干净验收与持久化

[脱敏控制台](evidence/v1.1/logs/core.log) 记录从 2026-12-27 03:45:31 到 04:12:25 UTC 的一次连续 `CAPTURE=1 ./demo test --yes`，退出 0。保留命令、测试结果、Flyway 输出与核账，过滤 Spring 启动噪声、认证与连接信息。测试源码、业务源码和启动配置均来自独立克隆的同一个提交，未在执行中覆盖脚本或重启测试。运行时对外部端口的探针额外发送了两次离线匿名找馆、一次受权指标读取和一次只读迁移历史核实，不改动交易夹具。

先逐个重启 Java 节点并重放同一笔购买；随后停应用、停 Compose 服务，重新启动并复查。[重启前的行数与摘要](evidence/v1.1/logs/persistence.json) 与重启后逐表相同。订单和卡各 40 条，范围 57 条，核销意图 32 条，到店 28 条，撤销 14 条，消息和回执各 78 条，通知 39 条。订单 #1 早于 Outbox。共 13 张表，包含不可见列 visits.member_id，排除会自然变化的会话。重启过程验证恢复后结果，未对整个滚动窗口作零失败率承诺。

[3aa7867](https://github.com/Dirk-Feng/climbhub-reference/commit/3aa7867) 是容量实验的干净克隆版本，与核心验收之间仅增加文档、证据以及热点等待采样和会员实验的规模字段，src、web、assistant、demo、infra、compose.yaml、pom.xml 逐路径 diff 为空。独立 PR 不合并。业务测试可按上方入口重建虚构数据，重建前先保存上次证据。

## 独立复核及修订后的检查点

分领域实施后再交叉复核。交易成员检查事件投递，消息成员核查实验、证据与接口，场馆成员检查交易和页面。集成时对照源码、数据库和用户可见流程分别处理。

- 5a46b76 处理人工重放后，旧消费者耗尽重试又把新一轮置为 DEAD 的风险。发送附领取版本头，失败处理检查版本与状态，旧格式仍可消费。测试覆盖重领和重放后尚未重新领取两个窗口。
- 77724f4 修订支付存储异常。不能持久保存编号时先提示用户，不发送请求，也不创建假的未决状态。浏览器用存储配额错误模拟这种环境。
- cca2fa9 与 464b25d 补充查询计划、修正实验指纹和聚合口径，把会员到店页的宽表关联放到游标限页之后。较早的 c.json 保留原驱动元数据，源版本以同一轮控制台的 git rev-parse 为准。
- 8b05f71 加入认证前的抢购保护，见[入口瓶颈](CAPACITY_REPORT.md#抢购入口为何需要提前保护)。新克隆取此完整提交 `8b05f7175a2065953b12b6007544f8801c406068`，Maven 和工具链参数与首轮相同。两个实例启动后[18 个版本的空库迁移和第二节点核对](evidence/v1.1/logs/final-start.jsonl)符合预期。新验收的 [Java 测试方法和耗时](evidence/v1.1/logs/java-final.json) 包含 24 个单元测试及 20 个真实 MySQL 集成测试，跳过 0。Checkout 5、Migration 1、Messaging 8、Security 6。

### 8b05f71 分段复测与间歇性超时

此检查点的单条 test 命令没有全程返回 0。保留原失败、同一工作副本后续逐段运行的前后顺序与退出码。没有清库或跳过失败用例，业务与测试代码、时限、断言均未在过程中修改。日志里的 /workspace/scratch 路径表示本机续跑脚本，只用于设置相同的实例、记录命令及调用启动器原有步骤。复现整套流程时从本页顶部的标准 test 命令开始。

1. [首次完整命令](evidence/v1.1/logs/finalcore.log) 从空目录编译到 46 个 Python 单测均通过。首次 smoke 的 find_gyms 用时 2,026.39 ms，触发 [io.py 的两秒保护](assistant/runtime/io.py)，助手告知未核实，命令退出 1。
2. [同栈从 verify_offline 开始](evidence/v1.1/logs/finalresume.log)，46 个单测和 smoke 重跑通过。找馆 378.11 ms，确认 372.09 ms。联动回归和[原题](evidence/v1.1/logs/agent-63-final.json)两种策略各 63/63，早期 baseline 26/57。随后完整扩展测试未通过。
3. 直接执行 `python -m evidence.agent.round3` 的相同入口，两次均为全量 116 题 × 两种策略。确认同时通过后，再用原 consent 和 context 模块，校验输出可解析并继续浏览器。相对 757559f 的 cases.py、challenge.py、evaluate.py、round3.py 没有评分逻辑变更。运行时只渲染本机实例号和端口。

| 扩展集 | dynamic | full | 复核 |
|---|---:|---:|---|
| [第一次](evidence/v1.1/logs/agent-115.json) | 115/116 | 116/116 | hypothesis 的第一轮 2,673.96 ms，没有工具返回字节，后续失去条件并要求补充。该行只保存首轮计数，不能从末轮推断确切异常 |
| [第二次](evidence/v1.1/logs/agent-retry.json) | 116/116 | 115/116 | partial-window 超时，3,443.13 ms，[退出 1](evidence/v1.1/logs/round-again.log) |
| [第三次](evidence/v1.1/logs/agent-116-final.json) | 116/116 | 116/116 | 各 212 轮，同一批次全部通过，[退出 0](evidence/v1.1/logs/round-retest.log) |

结果说明固定案例在此提交上可以完整通过，也明确留下时间稳定性问题。仅凭这一组共享主机实验不能确定调度、网关或数据库各占多少。下次应给每一轮而非仅最后一轮保存分段耗时和失败类型，同时控制主机竞争，不能用放宽冻结标准消除红测。

### 8b05f71 三端、库存与整栈

[浏览器及交易操作记录](evidence/v1.1/logs/browser-final.log) 接续 consent、context 和 visibility，按 verify 的原顺序执行 Playwright、独立数据库断言、排班、治理、交易、报价及 market。两种持锁顺序、重复取消、拒绝重试、过期表单、同价变更均通过。[报价请求与状态](evidence/v1.1/browser/revision-final.json) 和控制台共同记录商户与消费者 409、存储故障时没有付款 POST。100 个独立买家成交 10 个，其余售罄，50 个同号请求为 1 成交 49 重放，50 个同人不同号为 1 成交 49 限购。分别从两个实例读取指标，复核[最后一轮三条关联](evidence/v1.1/traces/final.json)。

滚动重启已启动第二节点，第一个节点在 Flyway 建立连接时出现 SocketException，超出连接时间，前段因此退出 1。确认存活节点可用、失败节点已退出后，仅对失败节点重新调用原启动器的 start。保留原数据和相同 jar。[同一测试的后续日志](evidence/v1.1/logs/resume-rolling.log) 包含第一次的异常原因、恢复后的 restart-check、全库 reconcile 和完整 restart_stack，退出 0。重启前后两次都按活动 14、订单 42 核验原号重放。全栈停启后，[13 张表的有序摘要](evidence/v1.1/logs/persistence-final.json) 一致，40 单、40 卡、57 范围、28 到店、14 撤销、32 核销意图、78 事件、78 回执、39 通知。这里验证了显式重试后的恢复能力。启动器不会自动重试该连接异常。

复测的 Java、Python、Web、MySQL 与中间件用同一份 8b05f71 运行代码，整个核心流程没有重置业务库或修改脚本。此后单独运行 [会员容量](evidence/v1.1/logs/member-final.log)，再由 faults 命令重建该隔离环境。性能对照中断和重试详见[容量报告](CAPACITY_REPORT.md)。

## 故障恢复

8b05f71 在全新演示数据上执行 [./demo faults --yes](evidence/v1.1/logs/faultstack.log)，退出 0。整个实例含 20 单、20 卡、1 条核销、38 条事件、38 条回执、19 条通知，最终交易与投影核对通过。以下只列各自专用主体的观测结果。

| 触发点 | 故障中 | 恢复及证据 |
|---|---|---|
| [停止 Python 并模拟异常流](evidence/v1.1/performance/assistant-faults.json) | 停机返回 503 用时 1,170 ms，替身截断响应为 583 ms，六条慢流 30.21–30.25 s，第七条约 36 ms 返回繁忙 | 核对订单 2、卡 2、核销 1，平台下架后 404，再发布。有效授权 0，恢复后助手 ok |
| [切换版本和停止 Redis](evidence/v1.1/performance/coherence.json) | 18 次交错读取有 17 次 OPEN、1 次 RESET，提交后另发 24 次均 RESET。停 Redis 时两次绕行，价格仍为 72，最后一份库存卖出一次 | 另一 JVM 原号重放成功，其他用户售罄。登录频率、退出与主体停用跨 JVM 生效，恢复后确认缓存实际命中 |
| [停真实 Kafka](evidence/v1.1/performance/faults.json) | 订单 5 发卡成功，事件 10、11 待发且无回执 | 重新启动后两条 DONE，各一回执 |
| 领取后发送前 SIGKILL | 21744 持有事件 13，PENDING、无回执 | 21740 接管，第二次领取后 DONE、一回执 |
| 消费提交与确认之间 SIGKILL | 21740 的事件 16 已 DONE、一回执 | 21744 日志确认同号重复投递，回执数仍为 1。两次杀进程均通过网关连续核实幸存节点的六个响应 |
| 旧格式、重复、无效和毒消息 | 事件 17 的 REPORT 再投三次，日报仍为 4 单、240 元。事件 19 消费重试耗尽后 DEAD、无回执 | 无效信封进入隔离记录。事件 19 人工重放后 DONE、一回执、一条重放审计。该主体最终 17 单、1,020 元，34 条回执分布到两个节点 |

发送状态保护由真实 MySQL 事务的可控时序验证。实际 broker 故障重点证明提交后补发、重新分配分区和重复消费的业务幂等。两种证据不能互相替代。两个 JVM 都在同一台机器上，不覆盖宿主机断电、Kafka 副本切主或机房级网络隔离。

## 压力结束与环境回收

[持续负载命令](evidence/v1.1/logs/sustained.log) 实际完成 918 秒，11,919 次请求中 21 次无可用上游，另有 6 次助手超时，保留全成功断言退出 1。之后同一数据库[分开核账](evidence/v1.1/logs/soak-ledger.log)退出 0。稳定阶段两次购票在停止发新请求时完成，故新增 598 笔订单、596 次核销。见[分位数、资源和失败分析](CAPACITY_REPORT.md#15-分钟混合负载)。[最终 down](evidence/v1.1/logs/retired-final.log) 退出 0，停止本次实例，保留专用演示数据卷。V1 的历史输出未被覆盖。

交付复核可用 `git diff 8b05f71 HEAD -- src web assistant demo infra experiments tests compose.yaml pom.xml Jenkinsfile .github`，应无差异。使用 `python3 evidence/v1.1/summarize.py` 无需连接数据库即可复算性能组。受控失败的退出码、成功复测和首次完整验收各自独立。
