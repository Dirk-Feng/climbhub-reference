# V1.1 实施记录

- 2026-12-27，远端 main、v1.0.0 与本地起点均为 757559f。创建 codex/backend-v1.1，无需移动标签或接触其他开发分支。
- 初始环境缺 javac、mvn。工作区补齐 JDK 21.0.13、Maven 3.9.11。已验证 Docker 29.9.2、Compose 2.40.3、Node 24、Chromium。./demo doctor 通过。
- 6452020 建立会员容量测试。隔离启动器使用 .run/<实例>，默认 v11，端口 19740–19749。CLIMB_INSTANCE 和 CLIMB_PORT_BASE 必须在后续所有命令保持一致。项目、容器和持久卷有独立归属校验。命令 ./demo up、./demo status、./demo down。基线重跑使用单独导出目录 base11，20740–20749。
- 下一步为旧版容量与正确性复现、分链路开发、V14 升级与双 JVM 验收。结果未出前不计为通过。

- f84ad96 隔离启动器已推送。bf05260、9d020f3、5e0c50c 提供租约裁决、看板与日报重建。c61ceb2、7e0615a 提供找馆摘要、同城处理和排班版本。d1a6d62、7ec056e、25e5bca 实现商品版本、可取消核销、会员分页。
- 72e88b9 接入 Failsafe，mvn test 跑单元，mvn verify 自动发现 *IT。b753a8f 增加助手限流、截断保护、MyBatis 计时和脱敏关联。首次并发构建共用 target 出现 ClassNotFound，废弃该结果。隔离单元回归 18 项通过。首次拉镜像超时的 IT 需用缓存镜像重跑。
- 新命令 ./demo soak --yes 默认 900 秒，./demo perf --yes 增加会员、索引、看板、缓存对照，./demo faults --yes 增加助手故障。下一步冻结提交，串行复核真实中间件与浏览器，用原始日志校验。
