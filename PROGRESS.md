# 参考实现进度

- 第 1 轮已跑通。初始 0218006，独立分支 codex/independent-climbhub。MySQL 8.4.13 空库四次迁移成功，三类账号登录退出、公开找馆、局部换线及越权拒绝已验证。Python 离线模型通过真实 Java 读取甲馆 88 元与 6 月 8 日换线时间。消费者入口首次构建通过。
- 当前命令（JDK 21、Maven 3.9、Compose、Python 3.10+、Node 22.12+）依次运行 docker compose up -d --wait、mvn spring-boot:run，另开终端 python3 -m assistant smoke、python3 tests/schedule.py。web 下 npm ci、npm run dev。
- 待完成下一步为接入交易控制器、对话转发、真实并发和回滚检查，随后补齐治理与前端、运行整体验收。暂未验证真实模型。
