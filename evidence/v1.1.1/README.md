# V1.1.1 可复核记录

所有数据来自本仓库的本地实例、固定业务时钟和模拟交易。系统时间按 Unix 时间戳或带时区的日志记录，和模拟营业日无关。旧版长期实验仍在 [v1.1](../v1.1)。

- logs 保留命令、版本、时间、退出码和测试输出，去除敏感行、冗长 Spring 日志及过长的整行对象。JVM 的 java.json 提取自实际 Surefire 和 Failsafe XML。未完成阶段不会补齐。
- old 对应 8473a98 的原应用、网关、数据库、缓存和助手。首次 up 失败后补启缺少的进程，快进到仅变更驱动的 13bbfc6，doctor 渲染测试文件并安装 experiments/requirements.txt。CLIMB_SOAK_SECONDS=180 仅用于开发诊断。启动和结束记录分别见 baseup、basemore、baseline、basereconcile 和 basedown。初始入口为 up，Java 未开实验专用分段记录。
- gzip 为压缩后的原始 JSON 或逐行 JSON，可用 Python 标准库解压。客户端记录仅含随机关联编号、协议状态、阶段及时间等测量数据。Java http、Python guide 和 gateway-events 为字段白名单投影，排除请求头、正文、完整 URL 和凭证。Java traceId 对应客户端 trace 及 Python id，parentTrace 关联助手的只读子请求。spans 的 client 关联实验请求，不能作为身份使用。时长 ms，startUs 和 endUs 是 Unix 微秒，ts 为秒。gc 文件使用 UTC。
- hostSamples 的进程 CPU 累积时钟、内存页及线程列见 procUnits，容器只采主进程。旧驱动 rssBytes 实为整个 cgroup memory.current，新版已更名。old/baseline.stat 从第一阶段之前开始独立每秒采样，首列 Unix 微秒，后续为 /proc/stat 总 cpu 行的原始字段。times 为 Docker 最近五次探测的起止时间和退出码，只覆盖相应窗口。未对缺测区间插值。
