# ClimbHub Reference

一套可本地操作的攀岩多商家演示。**全部主体、岩馆、用户、坐标和交易均为虚构，支付仅为模拟。** 使用 Java 21、Spring Boot 4、MyBatis、Flyway、MySQL 8.4、Vue 3 和 Python 标准库。默认助手用离线模型调度真实 Java 只读接口。无须模型密钥、地图服务或支付账户。

## 启动

在 Linux 或 macOS 安装完整 JDK 21、Maven 3.9、Node.js 22.12+ 和 npm、Python 3.10+、Docker 与 Compose v2（支持 `--wait`）。先启动 Docker。Apple Silicon 可用原生 JDK 与 Docker Desktop，镜像未强制指定 x86。首次运行需要下载依赖。

```bash
./demo doctor
./demo up
./demo status
./demo down           # 停止应用及数据库，保留数据
```

启动会编译应用，空库自动迁移并载入演示数据。仅监听本机，Java、Python、Web、MySQL 依次占用 18740–18743。独立 Compose 项目 `climbhub-reference`、数据卷 `climbhub-reference_reference-data`、数据库 `climbhub_reference`。端口冲突请先检查占用，日志在 `.run/{backend,assistant,frontend}.log`。本地密码仅限本机隔离演示，请勿公开部署。

| 入口 | 初始演示身份 |
|---|---|
| [岩友](http://127.0.0.1:18742/) | 点「模拟登录」选 user1 林小满（已有乙馆次卡）或 user2 陆青（空票夹） |
| [商家](http://127.0.0.1:18742/merchant/) | owner1 管理甲、乙、丙，owner2 管理丁。shop1 至 shop4 仅限各自门店 |
| [平台](http://127.0.0.1:18742/platform/) | platform |

管理端点击演示账号填入初始密码 `Climb123!`。新开户或重置时只显示一次临时凭证，首次登录强制改密。各入口独立登录退出，可同时开三个标签页。

## 十分钟体验

1. **建馆**　在平台新建主体，保存负责人凭证，点「建馆」。商家用新负责人登录改密，在「人员与授权」建档、任命、发放凭证。新店登录后可维护墙区、周模板和票卡。平台在「岩馆档案」上架。为复现找馆样例，建议体验馆填其他城市。
2. **换线与助手**　岩友使用示例问题，首选甲「山序 · 云栖馆」。商家用 owner1 在甲「营业与换线」为晨光缓板安排默认的明天 14–18 点换线。岩友点「再查一次」，改荐乙「山序 · 江湾馆」。解除后再问恢复甲。user1 勾选只读授权，依次点击次卡和后天追问，均选乙。
3. **模拟交易**　切换 user2，在甲购买 368 元双馆 5 次卡。商家「会员核销」按卡号查找并核销，票夹刷新后余 4 次，写评价。平台可隐藏、恢复。甲在「销售与到店」按流水撤销，余 5 次，评价失效，销售额不变。
4. **跨店**　owner1 切乙核销同卡，甲记销售、乙记到店。切丙「野径 · 北岸馆」可查卡但不能用。用 shop4 登录丁「山序 · 远峰馆」，同品牌也查不到该主体的会员。

默认北京时间固定在 2026-06-10 10:00，便于回放。可用 `CLIMB_TIME=live ./demo up` 或指定本地 ISO 时间。演示次卡按固定日期写入，换成实时钟后可能过期。

## 重建与自动验收

以下两个命令均会删除**本项目专用数据卷**。测试需系统 Chromium 或 `CHROMIUM_PATH`，也可先在 web 目录执行 `npm ci && npx playwright install chromium`。

```bash
./demo test --yes     # 从空库构建，单测、助手、浏览器、权限和真实 MySQL 并发回归
./demo reset --yes    # 清除测试记录并重新启动初始演示
```

加 `CAPTURE=1` 运行测试可更新截图。助手回归会更新脱敏样本。单独运行方法和结果见 [进度与验收](PROGRESS.md)、[设计取舍](DESIGN.md)、[助手与真模型验证](assistant/README.md)、[通用接口](CONTRACT.md) 与 [交易接口](COMMERCE.md)。
