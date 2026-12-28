# V1 对照组

2026-12-27 在独立导出目录运行 757559f。本机实例 base11、20740–20749。仅移植实例启动包装、端口和 Kafka 命名空间，使用 V1 的 14 个迁移、API 业务实现和查询。无支付供应商、无在线模型。会员与找馆驱动随 V1.1 提交，使用 before 分支。恢复时应使用独立目录和端口，勿对常用实例运行夹具。

- discovery-before.json 来自 tests/discovery_capacity.py，包含两次合法经营者的旧表单覆盖。
- member-before.json 是 tests/member_capacity.py 的 100 次分项记录，含脚本自身的十次预热。与另一实例的容器启动和 Maven 编译有重叠，延迟波动大。
- missing.log 记录用 V1 请求买商品 1 后，店 2 在第二个 JVM 用尽同卡，店 1 在第一个 JVM 核销，第二个 JVM 查店 1 原请求，再到第一个 JVM 重提的状态。操作使用独立登录，未保存凭证。
- baseline-check.log 和 .rc 是连续执行两组容量夹具及原 tests/market.py 的后续控制台与退出码。市场脚本在 PTTL 断言失败，后面的总账没有运行。一次同机冷 Compose CLI 的 PING 用时 3.412 秒，超过 TTL 观察窗口。V1.1 使用直接连接测量该窗口。
- revision.txt 摘录 Mockito 红绿测试，证明旧客户端未传版本时校验顺序不同。不能单凭这项断言推断真实数据库已发生覆盖。venue-red-* 为跨语言契约单测的失败样本。Outbox 旧谓词对照保存在 MessagingIT。
