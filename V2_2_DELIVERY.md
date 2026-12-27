# ClimbHub Reference V2.2 交付与审查

本版可以在本机从找馆走到购票、跨店核销、复查权益和重新规划。交易、授权与排班由 Java 裁决，助手只有查询能力。固定演示日期 2026-06-10，所有主体与订单均为虚构。体验请从 [README](README.md) 开始，源码和断点见 [六个案例](SYSTEM_ARCHITECTURE.md)。

**合并判断**。建议评审通过后将 V2.2 作为本地参考工程合入 main。当前没有复现出仍阻塞参考版的交易、授权或升级错误。正式整套有一次失败，修复后的两项单独通过，最终树没有第二次整套全绿记录。如果合入门槛要求同一提交整套全绿，应等下一次获准的独立验收。没有生产发布建议。

## 版本与取舍

| 检查点 | 可复核的变化 |
|---|---|
| main 和 v1.0.0 · `757559f73d24ab0522f79882a8c246d1457392b7` | 只作比较 |
| PR #3 · `18e38d2e554357bca48cb216922e54c56b75951d` | 从 V1.1.2 创建 `codex/integration-v2.2` |
| PR #2 · `b30e2b26f22f8de57fac5d5f7929c8cec6fbd835` | V2.1 为第二父提交 |
| `55ffd7e` → `e081f30` → `8ea426c` | 双亲合并、实卡联动、排班版本与跨实例恢复。后端整套取第三个检查点 |

最终代码为 `43cf81626861b1957aa1854c4faef4736ec0d6cf`，此后仅补证据、进度和交付文档。最终版本以集成 PR 顶端为准。

两线相对共同基线有 16 个同改路径，其中 11 个文本冲突。合并时同时检查新增工具、授权版本、时间语义、浏览器和脚本。保留模块化单体，避免在 Java 与 Python 之间复制支付或会员规则。

- **查询**。[Explore](src/main/java/hub/Explore.java) 和 [Venues](src/main/java/hub/Venues.java) 共用排班、墙区、在售价格和分页，summary 与 compact 互斥。25 馆同条件详情合计 338171 字节，摘要 6237，精简投影 4112。Java 按未舍入距离和 ID 排序。V1 以第 26 条提示截断，V2 逐日期分页，最多 200 条，仍有下一页时返回不完整。25、26、200、201 条、唯一第 26 条、跨日、特殊日、17 段营业等分别由 [MySQL 契约](src/test/java/hub/SecurityIT.java) 和 [规划回归](assistant/test_v22.py) 等覆盖。跨页遇到并发变化仍需复核。
- **权限与交易**。保留 Commerce、CommerceStore 的事务、库存和核销约束。AccessPolicy 区分会话、平台、经营范围与当轮票夹读取。[GuideAccess](src/main/java/hub/GuideAccess.java) 绑定会话及版本，偏好保存由本人显式确认。授权独立于城市、预算及用卡要求。历史已过期卡先排除再计入 256 张查询上限，超限拒绝返回残缺余额。
- **服务边界**。GuideBridge 继续使用流式 HTTP，Python 的 api、io、tools 复用连接、预算、取消和关联信息。V1 LangGraph 与 V2 循环共用 Java 事实。可恢复超时只保存白名单意图，追问重读事实。完全断链时无法保存尚未传回的首轮意图。用户撤权后，即使旧客户端重复发同意位也需显式重新授权。
- **产品和工程**。商家同步清理路由、登录态、弹窗和门店，迟到响应不能重建旧界面。岩友可比较场馆、切换 V1/V2、管理偏好和查验每场费用及出处。平台展示实际节点指标，Arena 展示注明来源的历史实验。启动器保留轻量、双实例和独立实验，普通启动无需权重。新增专项命令均限定当前实例。[接口](CONTRACT.md) 与 [Mac 指南](MAC_M5_REPRODUCTION.md) 给出细节。

## 数据升级

两线原 SQL 均按原内容保留。真实 MySQL 8.4 Testcontainers 的 [MigrationIT](src/test/java/hub/MigrationIT.java) 和 [BranchMigrationIT](src/test/java/hub/BranchMigrationIT.java) 按各自历史初始化，结果见 [构建与迁移摘录](evidence/v2.2/core/command.log)。

| 起点 | 实际执行 | 结果 |
|---|---|---|
| 空库 | 顺序执行 20 条 | 到 V16，重跑 0 |
| V14 | 先升 14.4，再执行 V15、V16 | 两段重跑均为 0 |
| V14.4 | 顺序 2 条 | 重跑 0 |
| 旧 V15 | 补齐 4 条，再顺序 1 条 | 重跑 0 |
| 旧 V16 | 补齐 4 条，顺序 0 条 | 重跑 0 |

对于已应用高版本却缺 14.x 的库，不能直接按常规启动处理。先停止写入，留存原库和可恢复备份，仅在隔离副本校验原 SQL、已应用版本、校验值及数据。限定目标为当前 15 或 16，核实 pending 恰好是 14.1–14.4 四项才单次启用 outOfOrder，随后 validate 并恢复默认配置升至 16。任何差异都应停止，保留原库。核对 20 条成功记录、历史订单、会员关系、visits.member_id、范围、撤销、幂等记录、会话版本、偏好和事件回执。未修改历史记录，未在正常启动开放乱序。本次只演练虚构小库，真实数据量、锁表时间、备份恢复演习及切换窗口仍需另测。

## 功能证据

以下测试分属不同种子库，订单号须连同运行号使用。Java、MySQL、Kafka、Redis、Caddy、Python 与 Chromium 运行于 Linux x86_64。环境初查和实际构建版本分别见 [环境](evidence/v2.2/environment.txt) 与 [命令摘录](evidence/v2.2/core/command.log)。使用 JDK 21.0.8、Maven 3.9.11、Python 3.12、Node 24。采样存在 CPU steal，本轮不报告机器容量或 Mac 性能。

**唯一一次后端整套**于 `8ea426c` 执行 `CAPTURE=1 ./demo test --yes`。[原始报告](evidence/v2.2/core/report.json) 退出 1，39 项通过，browser 失败，purchase-trace 受阻。Java 单测 34、MySQL 集成 32、Node 12 全过，Vue 构建成功。助手 Python 135 项中 134 通过，1 项神经索引测试因缺模型跳过。4 个 HTTP、9 个启动器、9 个前台和 11 个网关脚本用例通过。启动器单测会主动注入失败，真实步骤以 report.json 为准。

| 场景 | 运行结果与证据 |
|---|---|
| A 找馆 | [浏览器前半段](evidence/v2.2/core/browser-failed.json) 真实商家排班，甲→乙→甲，停车后乙，缺起点先澄清。[Java 场馆事实](evidence/v2.2/linkage/linkage.json) 与 [跨语言子读](evidence/v2.2/core/guide-trace.json) 可对照 |
| B 实卡 | [联动](evidence/v2.2/linkage/) 中 user2 在甲店模拟支付 368 元，得到适用甲乙的 5 次卡。查订单与会员、两份回执和通知。对照未授权、授权、撤销和旧授权重放，轮末临时授权 0 |
| C 核销和撤销 | 同一张卡在乙店核销三次后评价，撤销末次后余 3，原评价不再公开，重评 409。甲销售增 368 元，乙销售不变，乙有效到店增 2、撤销增 1 |
| D 多日规划 | 余 2 次的三场训练分别用两次权益和 88 元，撤销后重读，三场新增费用为 0，模拟余次 2、1、0。另见 [改期、引用和持久化](evidence/v2.2/copilot/v2-integration.json) |
| E 隔离与恢复 | 停 Python 时聊天 503，Java 完成购票核销。两版都在 A 节点单馆子读收到真实 HTTP 408，B 节点追问停车恢复乙馆，见 [定点注入](evidence/v2.2/recovery/)。[关页支付](evidence/v2.2/core/payment.json)、[核销 13 步](evidence/v2.2/core/desk.json)、[跨店请求](evidence/v2.2/core/cross-store-trace.json) 与 [重启快照](evidence/v2.2/core/persistence.json) 分开验证 |

双 JVM 100 次请求争 10 份，发 10 张。单用户 50 次请求发 1 张，同号 50 次发 1 张并重放 49 次。最后一次权益竞争得到 200 和 409。主验收里关页、模拟提交后丢回包、锁等待、撤销和取消均有恢复用例。整栈重启前后 46 单、46 卡、29 次到店流水、15 次撤销、90 个事件和 90 份回执核账一致。前台同号定位器已纳入具备浏览器依赖的标准流程、Jenkins 和 GitHub Actions。远程 CI 未执行。

## 失败、修复与验证口径

- [首次联动](evidence/v2.2/linkage/initial.json) 停机段成功，恢复后脚本把已打开的客户端再次作为上下文打开。改用 closing，在同库只补 exercise，见 [单项日志](evidence/v2.2/linkage/exercise.log)。没有将首次报告改绿。
- 仅一次 `CAPTURE=1 ./demo v2-test --yes` 的两组产品浏览器及 Arena 通过。其后 before 使用旧排班写入契约，缺 expectedVersion，HTTP 400。读取当前版本后仅运行 `./demo v2-check --yes`，接口、重启和 after 均通过。对照 [原报告](evidence/v2.2/copilot/initial.json) 和 [补测](evidence/v2.2/copilot/retest.json)。
- 历史退出等待问题覆盖了登录页状态、残留弹窗、店铺和旧请求。整套首次失败在 Chromium 读不到已经切换路由的注销响应体，服务端 200。测试改用 fetch 返回时复制原响应，仍检查 HTTP 状态、JSON 的 ok、密码、原会话、路由和登录按钮，未延长 14 秒。无法仅据此反推历史超时的唯一原因。
- [脚本](assistant/test_runtime.py) 把重试和体积上限分开，另测读时限、工具和整轮预算以及取消回收。保留真实 HTTP 验证。预算、日期、清空全部、单项取消、新对话、用卡要求与授权分离使用 [确定性夹具](assistant/test_v22.py)，跨 JVM 的 408 只在指定单馆请求注入到期时限。
- 后续代码检查点 `43cf816` 修正了过期卡挤占上限、展示距离舍入导致的误筛和同距离排序、恢复支付约束、启动器模式检查及 V1 轨迹标记。[复审专项](evidence/v2.2/review/) 包括 SecurityIT 14 项、Python 47 项、启动器 10 项、Vue 构建后 4 项浏览器测试，全部通过。与整套有重合，不能加总。模型标记测试使用模拟响应。

### 退出与订单追踪补测

用新的 `CLIMB_INSTANCE=v22ui CLIMB_PORT_BASE=20740` 运行 `./demo up` 和 `./demo journey --yes`。该实例未复用前一轮的库或日志。[报告](evidence/v2.2/journey/report.json) 中 browser 与 purchase-trace 均通过。对照 [14 个浏览器步骤与 257 个 API 响应](evidence/v2.2/journey/browser.json) 及 [三单追踪](evidence/v2.2/journey/purchase-trace.json)。

- 新主体注册、建两店、负责人首次改密、任命及店长改密、建活动、退出、负责人重新登录后精确核实双店权限。新跨店核销和评价撤销也通过。
- 本次种子库普通订单 #3、抢购 #4、丢回包恢复 #5 合计 397 元。共 6 条 DONE 事件，均与消费回执和支付审计关联。#5 故意阻断响应，浏览器没有原请求的成功响应记录，用户通过原请求号查回该单。
- 截图选录 [移动找馆](evidence/v2.2/screens/explore-mobile.png) · [计划](evidence/v2.2/screens/schedule-mobile.png) · [教材](evidence/v2.2/screens/source-touch.png) · [跨店](evidence/v2.2/screens/fresh-cross-store.png) · [支付恢复](evidence/v2.2/screens/payment-recovery.png) · [平台监控](evidence/v2.2/screens/operations.png) · [Arena](evidence/v2.2/screens/arena-final.png)。不同批次的画面按各自实例的业务时点截取。

## 助手质量与边界

评测均为已经看过的冻结题。保留原分组名、题目与判定逻辑，缺失的 traceId 不补造。历史材料保留在 [V2.1](V21_DELIVERY.md) 与 [V1.1.2](V1_1_2_DELIVERY.md)。命令、种子前提和实例位置见 [README](README.md)，截图见 [本轮浏览器](evidence/v2.2/screens/)。

| 入口与证据 | 观察到的结果 |
|---|---|
| 整套内 [V1](evidence/v2.2/core/original-summary.json) 与 [第三轮](evidence/v2.2/core/round3-summary.json) | 离线策略调用真 Java。简化基线 26/57，动态与全量各 63/63，扩展后各 116/116，包含 parking。逐题原文见同目录 gzip |
| `./demo agent-eval --experiment B --strategy dynamic --split all` · [V2](evidence/v2.2/arena/) | 公开业务用真 Java，私人状态模拟。69/69 与 50/51，合计 119/120。sport-override 要求顶绳和咖啡，目标场馆墙区资料只标注直壁、先锋，未据此宣称支持顶绳 |
| `./demo agent-eval21` · [V2.1](evidence/v2.2/arena21/) | 模拟 Java 与票夹，离线 64 个场景 104 轮，60/64。no-consent 拒绝未授权查询，评分期望澄清。pause 和 expansion-8 追问出发点，shop-closed 追问“现在”指哪个时间。四项均保留为失败 |
| `./demo rag-eval --lexical --split all` · [RAG](evidence/v2.2/rag/) | 本地重建与检索，两种切块、48 条开发题及 24 条历史留出题。按章节切分，BM25 和 lexical 的历史留出 Recall@5 均为 0.520833。引用可回查，召回仍有限 |
| `./demo mcp-test` · [MCP](evidence/v2.2/mcp.json) | SDK stdio 与直连的场馆、日历、知识结果一致，错误参数与私人请求被拒 |

V2.1 清单生成于合并工作树尚未提交时，所以记录的 Git HEAD 是 18e38d2，实际源码需连同 assistantDigest 理解。V2 与 V2.1 评测均早于最终复审，未在后续变更后全量重跑。200 家预算外仍可能漏馆，原 82 个候选快照中有两个目标在第 220 位。本轮对第 201 位的测试要求明确提示无法判断，未声称解决无限候选检索。

未找到可用官方模型缓存，原下载器有社区分发路径，本轮未下载权重。BGE、混合检索、可选精排、Qwen 等保留实现与历史实验。此前 Qwen 干净副本同题 27/27 中，26 个实际请求过模型的会话仅 14 个严格自主成功，其余 12 个靠回退，另有 1 个规则处理。本版离线通过数不能解释为模型成功率。未调用外部模型或付费服务，未执行 900 秒负载、容量矩阵、完整故障矩阵、GC 搜索或大规模推理。

## 后续决策

**审查顺序**。本 PR 包含两线历史，直接相对 main 看会出现大量已有证据。先看 `git show --no-patch --pretty=raw 55ffd7e` 核对父提交，再按下列顺序读差异。请保留双亲历史，不要把两个旧 PR 再依次叠加到同一份变更上。

```bash
git diff 18e38d2 HEAD -- src/main src/test infra demo
git diff b30e2b2 HEAD -- assistant web/src tests
git diff 55ffd7e HEAD -- src assistant web tests infra
```

1. **完整性**。已形成可运行、可调试、可展示的 Java 与 AI 全栈参考工程。优先审查历史升级和会话边界，再查支付、核销、Outbox 与规划消费的事实是否一致。Java 实例故障隔离仍有共享资源上限。
2. **M5 最后验证**。按 [指南](MAC_M5_REPRODUCTION.md) 核对 arm64 JDK、Caddy、Docker Desktop 和 Testcontainers socket、IDEA 单实例断点、DataGrip 只读核对、双实例冷启与重启、Chromium 登录切换和三单追踪。观察 16 GB 下的内存压力和 swap。神经模型另行单独测加载与超时。云端没有验证这些设备行为。
3. **个人学习**。先从原请求号恢复支付，追到 MySQL 行锁、唯一约束、事务回滚、Outbox 和 Kafka 消费幂等。再用一个 traceId 调试跨语言预算，比较动态工具与全量工具，尝试撤权、局部改期和检索漏召回。面试时区分项目已有实现和自己复现、修改过的部分。
4. **商业化差距**。最高优先级是资金和身份安全。需要真实支付回调验签、退款争议和渠道对账、生产身份与隐私管理、独立密钥和数据保留策略。随后补齐异地备份恢复、故障域、告警和服务等级、真实容量测试。对 AI 另需教材专业审校、外发约束、真实语言样本、新盲测和推理费用监控。当前模拟支付、虚构数据、单机组件和离线评测均不能作为生产承诺。
