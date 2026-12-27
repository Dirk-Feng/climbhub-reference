# V1.1.1 可复核记录

所有数据来自本仓库的本地实例、固定业务时钟和模拟交易。系统时间按 Unix 时间戳或带时区的日志记录，和模拟营业日无关。旧版长期实验仍在 [v1.1](../v1.1)。

- logs 保留命令、版本、时间、退出码和测试输出，去除敏感行、冗长 Spring 日志及过长的整行对象。JVM 的 java.json 提取自实际 Surefire 和 Failsafe XML。未完成阶段不会补齐。
- old 对应 8473a98 的原应用、网关、数据库、缓存和助手。首次 up 失败后补启缺少的进程，快进到仅变更驱动的 13bbfc6，doctor 渲染测试文件并安装 experiments/requirements.txt。CLIMB_SOAK_SECONDS=180 仅用于开发诊断。启动和结束记录分别见 baseup、basemore、baseline、basereconcile 和 basedown。初始入口为 up，Java 未开实验专用分段记录。
- gzip 为压缩后的原始 JSON 或逐行 JSON，可用 Python 标准库解压。客户端记录仅含随机关联编号、协议状态、阶段及时间等测量数据。Java http、Python guide 和 gateway-events 为字段白名单投影，排除请求头、正文、完整 URL 和凭证。Java traceId 对应客户端 trace 及 Python id，parentTrace 关联助手的只读子请求。spans 的 client 关联实验请求，不能作为身份使用。时长 ms，startUs 和 endUs 是 Unix 微秒，ts 为秒。gc 文件使用 UTC。
- hostSamples 的进程 CPU 累积时钟、内存页及线程列见 procUnits，容器只采主进程。旧驱动 rssBytes 实为整个 cgroup memory.current，新版已更名。old/baseline.stat 从第一阶段之前开始独立每秒采样，首列 Unix 微秒，后续为 /proc/stat 总 cpu 行的原始字段。times 为 Docker 最近五次探测的起止时间和退出码，只覆盖相应窗口。未对缺测区间插值。

用 `python3 evidence/v1.1.1/summarize.py` 重算，传入子目录名可限定单次实验，v1.1 表示历史长测。P 分位按原始样本升序后取向上取整的秩，包含失败。QPS 分母为各段实测时长之和，单类型也用全程时长。SQL、GC、命令数等累计值取首尾有效样本之差，滚动最大值可能包含开测前事件。单进程 CPU 份额换算为占用核数，主进程以外的容器命令和其余宿主活动未归因。缺失值不表示零。

gw 是初版网关对照的失败记录。after 是 8f52ee3 共用同一组容器和 Java 进程顺序进行的 21 组 quick 抢购、丢响应核销和 180 秒混合诊断。网关失败后已恢复为新配置。after/soak.json.gz 的总数仅针对该次新机构，afterledger 包括先前仍留存的模拟流水。quick 预热和 10 人组均不计入正式对照。该目录的 JVM 记录还包括网关阶段，分析时用 startUs、endUs、client 过滤。

gw2 为 de2eacf 复用开发实例、更新测试驱动后顺序执行的核销与网关重测。Java 和代理仍为 8f52ee3 的构建，未重建卷。两组策略完整事件在 gateway.json.gz，单独的 gateway-events 只保留最后一次启动的 Caddy 当前日志。目录内其他日志可能覆盖早先阶段，关联实验必须过滤时刻和请求编号。请勿累计重复归档里的相同业务流水。
