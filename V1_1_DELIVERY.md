# ClimbHub Reference V1.1 交付导航

任务分支 [codex/backend-v1.1](https://github.com/Dirk-Feng/climbhub-reference/tree/codex/backend-v1.1) 从 [v1.0.0](https://github.com/Dirk-Feng/climbhub-reference/tree/v1.0.0) 的 757559f 独立开发。[PR #3](https://github.com/Dirk-Feng/climbhub-reference/pull/3) 目标为 main，交付时保持未合并。沿用 Maven 制品名称 reference-1.0.0.jar 以保持启动方式，运行版本应看提交号。

| 从哪里开始 | 可以回答的问题 |
|---|---|
| [README](README.md) · [验收版本和原始证据](V1_1_ACCEPTANCE.md) | 如何在 Linux 或 Mac 选择实例、构建、回归、判定哪些结论实际成立 |
| [架构与分布式设计](BACKEND_ARCHITECTURE.md) | 两个 JVM 如何协调，哪些模块一起提交，哪些是独立只读请求 |
| [API](CONTRACT.md) · [核销状态与会员接口](COMMERCE.md) | 旧客户端能否重放，怎样找到真实流水，取消后还能否扣减 |
| [数据库与升级](DATABASE_OPTIMIZATION.md) · [Redis](REDIS_DESIGN.md) | 用版本写保护排班，用版本读隔离缓存，如何确认 SQL 代价 |
| [Kafka 与日报](KAFKA_RELIABILITY.md) · [观察一次请求](OBSERVABILITY.md) | 如何区分发送、入账与确认，如何修复损坏的日报 |
| [容量报告](CAPACITY_REPORT.md) · [十个专题和技术栈](BACKEND_INTERVIEW_GUIDE.md) | 实验改变了什么，收益与代价如何比较，哪些仍应亲手复现 |

## 业务验收路线

1. 用岩友端 user2 登录，确认票卡权益。另一标签用 owner1 在销售店修改相同价格的次数或范围。旧页面购买应要求重新确认。新请求必须带 revision，过时版本返回 409。成功单的同号重放仍按原商品、活动、金额和不可变权益返回，不能用同号购买另一件商品。
2. 商家进入前台，搜索可同时匹配会员号和卡号的编号，先确认身份再点开卡券、到店和撤销。查看权取决于主体，核销权还取决于当前门店是否在那张卡的历史范围内。核销响应丢失时可查原请求、重试或主动结束。取消与核销争同一张卡，已经成功则显示真实流水，需要纠错时另走撤销。双端竞争和断网重现由 tests/desk.py 与 web/desk.e2e.mjs 执行。
3. owner1 与 shop1 同时打开同一天排班。先添加午休，再由另一页延长营业。第二页收到冲突后保留草稿，重新读取再核对。对特殊日期、墙区、换线和闭馆使用同一门店版本。删除也必须带 expectedVersion。城市搜索同时接受带市和不带市的常见写法，未接入全国行政区划字典。
4. 平台进入消息与运行监控，从状态统计下钻，按事件类型、业务日和订单筛选，按订单核对卡、通知和日报。重放仅针对 DEAD。按店按日先核对再重建，新增交易不需要全站停写。恢复依赖订单、消息与回执完整。
5. 找馆列表返回紧凑数组，头部 X-Has-More 给出可继续翻页的提示。完整商品和范围留在详情。Python 用 25+1 判断候选截断，支持前一日延续加当日最多 16 段时间。保留 Java 业务权限复核和 Python 的 256 KiB 接收上限。

## 与 V2.1 合流的清单

仅依据任务说明中的 V15、V16 和本分支相对 757559f 的实际改动制定。本轮没有检查或改写 Agent 分支、PR #2 或它的数据，以下均须在后续集成分支复核。

- 先按 [迁移和合流操作顺序](DATABASE_OPTIMIZATION.md#迁移和合流操作顺序) 处理 V14、V14.4、V15、V16 四类数据库。保留历史脚本与 checksum。对应用顺序高于 14.4 的库需要显式演练，避免低版本被跳过。
- Python 仅改 `assistant/runtime/tools.py` 并新增 `assistant/test_venue_contract.py`。保留新分支的偏好、记忆和 scope 语义，同时重验城市标准化、摘要字段、日历 17 段、截断标志和候选排序。客户端如依赖列表中的 products、intro、notice，应改用详情。按需读价格和适用范围，不把完整商品目录放回候选。
- 逐字段比对 GuideBridge 的请求记录、事件行、进度、trace、answer 与 memory，核对 GuideAccess、AccessPolicy、白名单及撤权后的在途请求。新工具如需要更多数据应先设计有界 DTO，再加入 scope。检查 API 路径、NDJSON 事件上限、超时及授权释放。保持原有两种策略的冻结评分，并分别追加新能力测试。
- 逐项合并 demo、infra/supervisor.py、Compose、application.properties、前端找馆和经营台、CONTRACT、README、Jenkinsfile 与工作流。新端口和测试脚本必须纳入实例渲染，逐一确认命名空间、Kafka 原主题积压及消费者组。保留两类独立证据目录，重新跑三端、隐私、交易、故障和授权回归。
- 合流时不混跑新旧写入程序。旧核销不会写 attempts 或 member_id，旧排班和商品编辑也无法携带预期版本。升级前排空旧请求并停写，协调更新 Java、Python 和 Web。升级失败应按演练过的备份恢复，不能只切回旧 jar。

维护记录见 [V1_1_PROGRESS](V1_1_PROGRESS.md)。V1 的 PERFORMANCE、ACCEPTANCE、ROUND3_DELIVERY 以及原 evidence 中的历史数字均保留各自适用版本。
