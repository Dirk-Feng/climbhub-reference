# V1.1 实施记录

- 2026-12-27，远端 main、v1.0.0 与本地起点均为 757559f。创建 codex/backend-v1.1，无需移动标签或接触其他开发分支。
- 初始环境缺 javac、mvn。工作区补齐 JDK 21.0.13、Maven 3.9.11。已验证 Docker 29.9.2、Compose 2.40.3、Node 24、Chromium。./demo doctor 通过。
- 6452020 建立会员容量测试。隔离启动器使用 .run/<实例>，默认 v11，端口 19740–19749。CLIMB_INSTANCE 和 CLIMB_PORT_BASE 必须在后续所有命令保持一致。项目、容器和持久卷有独立归属校验。命令 ./demo up、./demo status、./demo down。基线重跑使用单独导出目录 base11，20740–20749。
- 下一步为旧版容量与正确性复现、分链路开发、V14 升级与双 JVM 验收。结果未出前不计为通过。
