# ClimbHub Reference 第三轮交付报告

2026-12-27 · [原 PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1) · [验收矩阵](ACCEPTANCE.md) · [技术栈与源码](TECHNOLOGY.md) · [面试练习](INTERVIEW_GUIDE.md)

## 1. 接手状态

核对远端后在 `Dirk-Feng/climbhub-reference` 原分支继续。接手点 `5da2104` 已包含 `6df6831` 第二轮代码、问题复现和 53 个冻结案例。工作区干净，完整保留第一轮 `174c950` 以来的提交和证据。详细顺序见[进度](PROGRESS.md)。

## 2. 本轮新增

消费者能沿位置图、岩馆日历、商城、票夹与评价走完一次消费。商家可核对上一次到店，平台可从订单查两类事件、回执和所属销售日报。助手将本轮筛选、对话授权和 Java 查得的业务事实分开处理。所有支付和业务主体均为本地虚构数据。

## 3. 五项专项验证

| 问题 | 实测结果 |
|---|---|
| 核销响应丢失 | [旧版](evidence/round3/desk/before.json)从 5 次扣到 4 后又扣到 3。[新版](evidence/round3/desk/after.json)刷新同一标签可恢复流水，未决时按原号重试。两次请求同时等锁也只扣一次。可识别已撤销流水，下一次真实到店使用新编号。 |
| 次卡授权 | [跨节点回放](evidence/round3/agent/consent.json)覆盖开启、撤回、清空条件、普通咨询、旧勾选、追问和重新同意。未恢复授权时不会读取个人权益。 |
| 连写预算 | 有无标点的“两小时预算50元”均能保留上限，不再给出 88 元馆。中文数量、时长、距离、偏好、严格上限和纠正见[回归测试](assistant/test_round3.py)。 |
| 交易回滚 | 原范围外键失败发生在写 Outbox 之前。[新测试](src/test/java/hub/CheckoutIT.java)在真正提交前确认库存、会员、订单、卡、两店范围、审计和两条事件都已写入，再抛业务异常。事务外快照复原，同号重试及重放只发一张卡。 |
| 会员与卡重号 | 构造两位会员，最终验收的卡 #6 和会员 #6 分属两人。综合搜索显示命中来源并要求选人，指定类型可精确查询。确认页核对门店、会员、卡和权益。[碰撞画面](evidence/round3/desk/collision.png) |

## 4. Java 工程

维持模块化单体。核销入口用请求与回执 record 表达业务，服务按操作员和门店查询同一快照，跨店扣减与撤销继续锁卡行。商品门店范围改为批量写入。真实 MySQL 新增跨日乱序撤销、全部撤销恢复未激活和两类卡有效期右边界测试。职责和断点见[架构](ARCHITECTURE.md)及[工程决策](ENGINEERING_DECISIONS.md)。

## 5. Redis 与 Kafka

同一排期版本在进程内合并回源，跨实例保留 Redisson 和超时复查。Redis 停机时通过数据库保证库存。[故障实验](BUG_AND_EXPERIMENT_LOG.md)覆盖断开 broker、发送前强退、消费提交后确认前强退、隔离与重放。真实重投同一日报事件三次，目标店仍为 4 笔、240 元。实验结束时全库 36 条事件对应 36 份回执。V14 以数据库 UTC 时间计算投递延迟，保留历史未知值。

## 6. Agent Harness

默认离线。LangGraph 串联理解、工具选择、并发只读查询、证据校验与纠错。扩展模型适配层的结构化提案、调用上限、超时、用量统计和多模型比较。模型提出条件与候选，程序保护授权和硬条件，Java 决定营业、价格、墙区和个人卡权益。[上下文实验](evidence/round3/agent/context.json)显示，摘要能保住短历史遗漏的条件，动态工具也可能因漏识别评价需求而少读证据。

## 7. 冻结案例对照

固定 2026-06-10 10:00 与种子数据。每种策略 116 个场景、212 个用户轮次，按场景末轮评分。两种策略结果相同，案例和评分文件摘要一致。

| 离线策略 | 原 63 例 | 新增 53 例 | 合计 |
|---|---|---|---|
| 动态工具 | 63 → 63 | 40 → 53 | 103 → 116 |
| 全量工具 | 63 → 63 | 40 → 53 | 103 → 116 |

[初测](evidence/round3/agent/metrics-before.json) · [复测](evidence/round3/agent/metrics-after.json) · [失败归因、分项指标与代价](AGENT_DESIGN.md#冻结的-116-个场景)。复测动态工具定义字节约少 78%，两种策略末轮均调用 160 次工具。该结果仅说明固定任务集上的离线行为。

## 8. 三端实拍

Playwright 驱动本地 Chromium，页面读取真实演示服务。可查看[手机找馆](evidence/round3/screens/explore-mobile.png)、[桌面地图](evidence/round3/screens/location.png)、[营业日历](evidence/round3/screens/calendar.png)、[助手推荐](evidence/round3/screens/recommendation.png)、[商家核销恢复](evidence/round3/desk/recovery.png)、[平台订单联查](evidence/round3/screens/order-impact.png)与[交互记录](evidence/round3/screens/checks.json)。

## 9. 性能与反例

`e628ef4` 在 Linux 单机 4 核配额、16 GiB 下运行独立实验。20 万事件同一排序取 100 行，索引反向扫描将查询 P95 从 186.217 降至 2.222 毫秒，结果顺序一致。这个数字仅覆盖单条查询。24 个并发请求同时遇到缓存到期，九轮 SQL 次数中位数从 24 降至 3，P95 中位数反而从 214.038 升到 223.482 毫秒。异步投影的 HTTP P95 也高于同步组。详见[实验与反例](PERFORMANCE.md)。

## 10. 自动化验收

在 GitHub 的全新克隆执行 `CAPTURE=1 ./demo test --yes`，退出码 0。空库迁移和 V6 升级至 V14、11 项 Java 单元、8 项隔离 MySQL 集成、43 项 Python、前端类型检查与构建、离线评测和真实浏览器流程均通过。100 请求竞争 10 份商品仅成交 10 单，跨店末次仅一家成功。12 组主浏览器流程以外另做助手授权、订单联查及前台专项。

总账核对 36 单、36 张卡、22 条到店、12 条撤销、70 条事件、70 份回执及 35 条通知。滚动重启和全栈停机再启动均通过，12 张业务表的有序行摘要一致。复位后保留 1 笔历史订单和 1 张卡，三个页面与全部服务就绪。[终端摘录](evidence/round3/verification/clean.txt) · [持久化](evidence/round3/verification/persistence.json) · [复位](evidence/round3/verification/reset.txt)

## 11. 已实现但未实测

原生工具调用、结构化输出、轮次及用量限制已用协议替身测试。真实模型单题入口 `./demo live`、跨模型和跨策略批量脚本尚未接入供应商，本轮没有发起付费调用。未使用真实 Mac 或远端 Jenkins 执行器。手机视口由 Chromium 模拟。

## 12. 边界与后续

本地模拟支付、演示账号和单 broker 仅适合教学。前台恢复依赖同一操作员的同一标签页，关闭后先查流水。撤权以对话为范围，需成功提交，其他会话没有全局开关。离线解析主要覆盖中文单城市、单时间窗，仍有复杂否定、候选截断和摘要遗漏风险。下一步优先在 M3 实机复跑，并另采集未见问题做人审。

## 13. Mac 启动与复测

Apple Silicon 建议使用原生 JDK 21、Maven 3.9、Node 22.12+、Python 3.11/3.12，安装 curl 并先启动 Docker Desktop，给 Docker 分配约 4 核、至少 6 GB 内存。首次需联网取依赖。用有权读取私有仓库的账号执行。

```bash
git clone -b codex/independent-climbhub https://github.com/Dirk-Feng/climbhub-reference.git
cd climbhub-reference
./demo doctor
./demo up
./demo status
```

入口为 [岩友](http://127.0.0.1:18742/)、[商家](http://127.0.0.1:18742/merchant/)和[平台](http://127.0.0.1:18742/platform/)。[账号和场景](README.md)可直接用于演示。仅需停止并保留数据时运行 `./demo down`。

**以下带 `--yes` 的每条命令都会重建本项目专用卷**。仅在可丢弃的演示环境串行执行。保留每次结果后再开始下一项。

```bash
(cd web && npm ci && npx playwright install chromium)
CAPTURE=1 ./demo test --yes
./demo perf --yes
./demo faults --yes
./demo reset --yes
./demo status
```

## 14. 版本与 PR

- 分支 `codex/independent-climbhub`，沿用[原 PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1)，保持打开、未合并。
- 性能与故障验证 `e628ef4`。全新目录整栈验收 [`2fb1330`](https://github.com/Dirk-Feng/climbhub-reference/commit/2fb13304704d54c88b7db4d99a01cd6fc6e21e61)，之后仅归档实测结果与文档。交付提交完整 SHA 见 PR 顶部，也可在同步分支后执行 `git rev-parse HEAD`。未强推，未合并 main。

## 15. 冻结建议

建议将通过全栈验收的版本及其配套证据冻结为第一份本地稳定参考工程。保留已知性能反例，后续改动以相同数据与脚本复测。本次未创建标签、发布版本或合并 PR。
