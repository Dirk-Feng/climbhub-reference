# 第二轮进度与恢复入口

唯一项目 Dirk-Feng/climbhub-reference，保留 `174c950` 为首轮性能、授权和助手基线。沿用 `codex/independent-climbhub` 与 [PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1)，不合并。以下按实施依赖记录。

- [x] M0 已核实本地、远端任务分支、打开的 PR 均为 174c950，工作区干净。基线 ./demo status 三端可用。查阅 12 个主类、V1–6 和首轮测试。复现停车条件误识别与一公里限制丢失，见 evidence/agent/baseline-174c950.json。
- [ ] M1 安全过滤器、登录节流、模块重构、索引与批量分页
- [ ] M2 Redis/Redisson 跨进程重建、双实例与故障边界
- [ ] M3 商城、库存、限购、Lua、发卡、Kafka 双链路、通知和重放
- [ ] M4 现代助手、会话、流式、动态工具、评测与安全
- [ ] M5 三端产品、全新主体跨端流程和视觉实测
- [ ] M6 压测 A/B/C/D、故障、JUC、并发、可观测、CI
- [ ] M7 独立审查、干净构建、验收矩阵、技术决策与面试资产、更新原 PR

`5731fe5` 冷启动首次找馆触发 2 秒上限，保留失败轨迹。原配置不变重试已通过 12 组真实浏览器操作，另核对浏览器订单与 Prometheus、审计、消费回执的关联。启动器增加真实找馆就绪检查，下一步重新干净克隆跑全套。JUnit Jupiter 5.14.3 独立 9 项单测通过。

`120e14a` 复跑完整故障命令通过。首次从 GitHub 新 clone 运行 `CAPTURE=1 ./demo test --yes`，Java/Vue 构建后、助手启动前快进至 `9e30799`。9 项单测、4 项 Testcontainers、31 项 Python 及 63 例双策略通过。新主体尚未上架时旧浏览器断言错误期待 LIVE，实际 DISABLED。改为先明确门店未公开，再检查上架之后相同活动 LIVE，保持其余断言。下一步从包含这一变更的提交重新 clone，全套回跑。

`c4eef96` 空库运行 `./demo perf --yes` 成功。A/B/C/D 和 JUC 原始结果已落盘，453 笔订单、453 张卡、904 事件与回执、452 条通知，含 V4 一笔历史订单。首次开发视口演练通过，`542c4ba` 记录整条浏览器脚本。已复查真模型协议、授权、错误信封、凭证脱敏和公开字段。下一步全量故障与独立 checkout 重跑。

`21e551e` 三端与 `0313e60` 实验驱动已推送。V12 真实故障已跑，Kafka 停机、两处进程强退、重复、无效信封和失败重放均恢复。Redis 停机、并发换线、价格、撤销授权已跑。Testcontainers 4 项通过。Playwright 通过开发端口完成全新主体流程，下一步 `./demo perf --yes`、`./demo faults --yes` 和独立目录 `CAPTURE=1 ./demo test --yes`。旧报告保留作历史，最终状态以 ACCEPTANCE 为准。

`ee49db9` Java 核心、`42bc162` Agent 与统一入口已推送，Vue 类型化构建通过。已跑 `python3 tests/market.py`、重启双节点后 `--restart-check`、跨店竞争和 100/200 并发 C 首测。真实 MySQL Testcontainers + MockMvc 3 项通过。Agent 首轮回归与 63 例双策略离线评测已跑。实验 A 独立数据库生成 10 万订单，5 组查询等价。接下来运行隔离故障注入、冷/热缓存与消息对照，重跑干净验收。

在 `f43847e` 后已实现 M1–M3 主链路及多实例只读授权，M4/M5 并行联调中。`mvn package` 7 项测试通过。空库 V8 第一次报列级 CHECK 跨列，移到表级修复。V1–11 全量迁移成功，双 JVM 已从同库启动，18749 网关、18741 离线助手健康。实测公开列表、详情、平台指标、事件面板、商户日报和本人收件箱。下一步先跑评测和交易竞争，补完整故障、压测与干净环境复跑。入口 `source .run/env && ./demo up`。

已执行 `docker compose up -d --wait redis kafka`，真实 Redis 7.4 与 Kafka 3.9.1 就绪。首次 Kafka 卷挂载目录不可写，改到镜像内归属 appuser 的路径后可用。Caddy 2.10.2 通过上游 SHA512 校验及配置检查。当前环境使用仓库忽略目录的 JDK/Maven，可先 `source .run/env`。下一步在该分支继续 M1–M5 联调，暂未完成整体回归，不调用任何收费模型。

---

# ClimbHub Reference 进度与交接

仅记录本参考仓库。基线 `0218006`，任务分支 `codex/independent-climbhub`，目标 `main`。[PR #1](https://github.com/Dirk-Feng/climbhub-reference/pull/1) 已创建，交付时处于打开、未合并状态。分步提交与实际验证如下。

| 检查点 | 已完成 | 当轮实测 |
|---|---|---|
| `70d2881` | 独立 MySQL、权限、公开查询、营业规则、前端找馆和 Python 初次读取 | V1–V4 从空库迁移，Java→MySQL 与 Python→Java 取数，跨主体拒绝、临时闭馆覆盖换线 |
| `36052c3` | 订单、会员、发卡、核销、撤销、对话桥接 | 真实 InnoDB 最后一次并发、同键重试、故障回滚 |
| `59ac8b7` | 主体治理、人员、审计、评价统计 | 换任保留店账号，旧会话失效，停用及分级恢复，评价失效，跨店对账 |
| `94c4c2f` | 三端 Vue 工作流 | npm 构建，390 和 1320 像素视口检查 |
| `ebf790f` | 只读助手、工具适配和脱敏轨迹 | 离线模型与真实业务接口，五轮推荐甲、乙、甲、乙、乙 |
| `9799984` | 增加统一启动、浏览器、同价变更保护、读卡范围及竞争回归 | 见下方证据 |

## 可恢复命令

根目录先执行 `./demo doctor` 与 `./demo up`。查看 `./demo status`，停止用 `./demo down`。依赖、演示账号与体验路线见 [README](README.md)。`CAPTURE=1 ./demo test --yes` 删除并重建本项目专用卷，自动构建和回归。验收后要回到初始演示可用 `./demo reset --yes`。单项复测使用同一套固定时钟演示，不要并发执行会改相同业务数据的套件。

| 验证 | 命令或证据 |
|---|---|
| 营业计算 | `mvn test` 和 `python3 tests/schedule.py` |
| 账户、审计、隐藏门店及恢复 | `python3 tests/governance.py` 和 `python3 tests/visibility.py` |
| 交易、并发、撤销与对账 | `python3 tests/commerce.py`，仅测基础链路可加 `--core` |
| 模型适配与工具异常 | `python3 -m unittest discover -s assistant -v` |
| 固定时钟的跨语言回归 | `python3 evidence/agent/regression.py` 和 [公开数据复查、工具轨迹与回答](evidence/agent/roundtrip.json) |
| 三端浏览器 | web 下 `CAPTURE=1 npm run e2e`，见 [流程与视口记录](evidence/screens/browser.json) |

## 独立审查与修复

- 固定店账号换任后，旧审计姓名会跟随新店长变化。V5 在操作当时保存姓名，测试核对换任前后同一行完全相同。
- 缺模板且只有半天临时闭馆时，旧月历会把整天显示为关闭。已按临时区间并集判断，补测局部和全天。
- 检查支付与核销行锁、幂等唯一键、卡范围查询和评价流程。发现同价改变权益可能沿用旧页面提交。V6 增加版本校验。首次完整测试捕获 SQL 未更新版本，修复后复跑旧版本的编辑和支付拒绝用例。
- 助手曾误读跨上午和下午的时间、带符号预算。补充解析和澄清，增加工具总超时、禁用本机读卡重定向与代理。前端已修正账号切换后授权状态、从助手跳转的目标日期、临时凭证展示和首轮过滤请求。

交付前已运行 `./demo reset --yes` 并重新检查。初始数据为两个主体、四家门店、一笔次卡订单、零到店、零登录会话。三端及服务健康检查通过，离线助手再次推荐甲。

## 代表页面

[手机找馆](evidence/screens/explore-mobile.png) · [详情](evidence/screens/detail-mobile.png) · [推荐](evidence/screens/assistant.png) · [票夹](evidence/screens/wallet.png) · [桌面找馆](evidence/screens/explore-desktop.png) · [核销](evidence/screens/merchant.png) · [营业维护](evidence/screens/schedule.png) · [对账](evidence/screens/ledger.png) · [平台](evidence/screens/platform.png)

## 验收结果和限制

- **实测通过**　[完整输出与空库迁移](evidence/acceptance.txt) 已省略本机路径。Linux x86_64、JDK 21.0.8、Maven 3.9.11、MySQL 8.4.13、Node 24.22.3、Python 3.12.14、Chromium 156。六份 Flyway 迁移、4 项 Java 单测、13 项 Python 测试、5 组三端 Playwright 流程、全部 HTTP 与 MySQL 断言通过。两个独立请求返回 200 和 409，余额 0、有效流水 1、总流水 1。复测另一家店赢得竞争，数据库断言相同。停止重启前后订单均为 16 笔，模拟金额合计 2976 元。
- **仅离线验证**　助手由模拟模型选择工具，Java、Python 服务和数据读写均实际运行。超时、无效参数和矛盾输入含故障注入。真实模型适配器只做协议替身测试。没有真实模型用量或效果数据。
- **未验证**　未调用付费服务，未在 macOS Apple Silicon 或其他浏览器实机复测。Flyway 运行时提示其 MySQL 验证版本止于 8.1，本次在 8.4.13 实际迁移成功。真实模型另见 [单独验证命令](assistant/README.md)。
- **已知边界**　适用于本机单实例。公开查询最多返回 50 家，前台一次最多返回 50 名会员，运营报表按全部历史汇总。中文助手主要支持单城市、单日、单段时窗，复杂表达可能需改问。没有现场开放确认或逐条线路库存，分次查询之间可能有新变更。没有已知阻断本轮体验的缺陷。真实支付、课程等扩展没有实施。
- **下一步**　复核 PR 时先看 [三项设计取舍](DESIGN.md)、[并发验证](tests/commerce.py) 和 [助手回放](evidence/agent/roundtrip.json)。若更改排期、权益或工具协议，优先从空库重跑上述命令。独立分支交付，保留合并决策给仓库维护者。
