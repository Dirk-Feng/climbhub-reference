# 第三轮浏览器记录

在同一个干净克隆 `2fb1330` 运行 `CAPTURE=1 ./demo test --yes`。截图由 Playwright 在 Chromium 156 中操作本地应用时保存。初始数据固定在 2026-06-10 10:00，测试中新建的经营主体、订单和金额都是虚构数据。

| 岩友端 · 找馆 | 岩友端 · 助手 | 岩友端 · 票夹 |
|---|---|---|
| ![手机找馆](explore-mobile.png) | ![助手推荐](recommendation.png) | ![查看次卡](passes.png) |

| 路径 | 画面与核验 |
|---|---|
| 位置与排期 | [桌面首页](explore-desktop.png) → [相对位置图](location.png) → [馆内](detail.png) → [营业日历](calendar.png) |
| 购买与到账 | [票卡商城](market.png) → [支付回包丢失](journey/payment-recovery.png) → [订单](journey/order.png) · [站内消息](journey/messages.png) |
| 只读助手 | [次卡授权](consent.png) · [桌面对话](assistant.png) · [工具轨迹](journey/assistant-trace.png) |
| 商家 | [工作台](merchant.png) · [换线](journey/schedule.png) · [会员号与卡号重叠](../desk/collision.png) · [核对已入账流水](../desk/recovery.png) · [经营统计](journey/analytics.png) |
| 平台 | [治理中心](platform.png) · [模拟交易](journey/platform-orders.png) · [单笔投递与销售店日报](order-impact.png) · [商品治理](journey/governance.png) |

[第一组记录](browser.json)含 12 组业务步骤、9 份助手轨迹、229 次响应和 [32 张流程截图](journey)。其中唯一的 404 是隐藏活动后的可见性检查。[第二组记录](checks.json)含 13 张视口截图、8 轮对话及单笔订单联查。[前台专项](../desk/after.json)另有两张截图和 11 个数据库检查点。各组截图对应不同操作时刻，脚本按组执行。

复跑时第一组输出到 `evidence/screens/`，第二组在 `evidence/round3/screens/`，前台专项在 `evidence/round3/desk/`。本目录将第一组的图单独归档到 journey，避免与第二组同名文件混淆。

另有一次开发期[只读宽度检查](widths.json)，在本地独立前端端口依次加载首页、1 号店详情、商城、1 号活动和助手，每页测 13 种宽度（320–1366 px）。各次文档宽度等于视口宽度，检查的按钮和导航等元素未出现超过 3 px 的横向溢出。此探针只测布局，未计入干净克隆的功能测试。
