# 参考实现进度

- 第 1 轮已跑通。初始 0218006，独立分支 codex/independent-climbhub。MySQL 8.4.13 空库四次迁移成功，三类账号登录退出、公开找馆、局部换线及越权拒绝已验证。Python 离线模型通过真实 Java 读取甲馆 88 元与 6 月 8 日换线时间。消费者入口首次构建通过。
- 当前命令（JDK 21、Maven 3.9、Compose、Python 3.10+、Node 22.12+）依次运行 docker compose up -d --wait、mvn spring-boot:run，另开终端 python3 -m assistant smoke、python3 tests/schedule.py。web 下 npm ci、npm run dev。
- 待完成下一步为接入交易控制器、对话转发、真实并发和回滚检查，随后补齐治理与前端、运行整体验收。暂未验证真实模型。

- 第 1 轮对应 70d2881 已推送。第 2 轮增加交易与对话，执行 python3 tests/commerce.py --core 通过；真实 InnoDB 上最后一次竞争只有一个新请求成功、同键重试不扣次，写入末段外键失败时四表行数不变。另开终端 python3 -m assistant 可通过 /api/chat 进行离线模型对话及短期只读授权。
- 下一步验证多店治理、评价和对账、人员换任及三端。真实模型仍未调用。

- 第 2 轮对应 36052c3 已推送。第 3 轮平台、经营授权、评价、对账、换任与审计已接通。python3 tests/governance.py 与 python3 tests/commerce.py 均通过。复核修复换任后的历史姓名、缺少模板时的部分闭馆月历、交易中的会话校验。python3 evidence/agent/regression.py 实测离线模式甲→乙→甲→乙→乙，等完成助手约束解析优化后再保存最终记录。
- 接下来优先验证商家平台界面、统一脚本、清库重跑、独立审查和交付说明。未联系任何付费模型。

- 第 3 轮治理与对账对应 59ac8b7。商家和平台桌面入口已接入，web 下 npm run build 成功。已检查 390px、1320px 找馆页。下一步跑 Playwright 全链路与统一启动脚本，复核建议时段及临时凭证交互。

- 94c4c2f 对应三端。助手约束识别、工具选择、反馈分组与受限读取已复测。python3 -m unittest discover -s assistant -v 通过 12 项。python3 evidence/agent/regression.py 在真实业务系统上复现推荐变化与拒绝场景，证据保存在 evidence/agent/roundtrip.json。脚本中的商家操作只在测试客户端执行。下一步统一从空库复跑。
