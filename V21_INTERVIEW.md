# 从一笔可复查的报价学 Agent 工程

这个仓库是 AI 辅助实现的独立练习。面试时只把亲自读过、运行和验证过的部分作为自己的学习经历。不能拿本项目的虚构业务、压测或模型数据冒充生产经验。

## 第一次阅读，沿着用户的一次修改走

以「杭州周四与周五下午练两场捏点，优先使用次卡，新增总预算 90 元」为例。把「优先」改成「只用」，然后撤权。先写下你认为每一步可以读取的事实，再检查实现。

| 顺序 | 建议断点 | 读完应能验证的事实 |
|---|---|---|
| 1 | [GuideBridge](src/main/java/hub/GuideBridge.java)、[GuideAccess](src/main/java/hub/GuideAccess.java)、[GuidePreferences](src/main/java/hub/GuidePreferences.java) | 用户身份在哪里绑定，本轮凭据什么时候失效，如何阻止旧会话状态覆盖新版本。比较长期偏好和当轮授权 |
| 2 | [state.update_payment、bind](assistant/copilot/state.py)、[Copilot.prepare](assistant/copilot/runtime.py) | 把原话分解成窗口、卡种、硬度、费用口径和课程目标。撤销条件和撤销读取权限各影响什么 |
| 3 | [Decisions.decide、local](assistant/copilot/provider.py)、[skills](assistant/copilot/skills.py) | 画出每步模型真正可见的动作。没有多选项时，单次工具命中不能证明自主规划。检查 schema、返回用量与最终决定来源 |
| 4 | [Copilot.loop、validate_batch](assistant/copilot/runtime.py)、[RemoteReads](assistant/copilot/public.py) | 哪些读取可并行，何时可以重试。确认一次请求里不能混用两家店的评价和报价。区分工具调用、底层 HTTP 与模型调用 |
| 5 | [Explore](src/main/java/hub/Explore.java)、[Venues](src/main/java/hub/Venues.java)、[Choices、payments、solve](assistant/copilot/planner.py) | 对照轻量最低价与全部商品，填写一次账本，跟踪首次激活和最后一次抵扣。先按条件筛选，再决定该让谁参与排序 |
| 6 | [coaching.select](assistant/copilot/coaching.py)、[Library](assistant/rag/guided.py)、[lessons.session](assistant/copilot/lessons.py) | 按编号找回教材原句，核对它与当场动作的对应关系。分别检查资料不足、墙区不符、与需要现场确认的情形 |
| 7 | [Answer](web/src/agent/Answer.vue)、[outcome](web/src/agent/outcome.ts)、[Trace](web/src/agent/Trace.vue) | 费用从哪个字段来，为什么不在前端再做一遍规划，何时应隐藏旧的权益差额 |
| 8 | [锁定题目](assistant/arena21/RUBRIC.md)、[实际网络记录](assistant/arena21/transport.py)、[评分](assistant/arena21/grade.py)、[分母](assistant/arena21/report.py) | 不运行模型也能解释一条失败。查证发起、收到、回退、最终成功以及用户真实看到的答案 |

## 第二次阅读，用实验挑战自己的理解

从根目录先执行 `./demo doctor`、`./demo up`，保留默认时钟。以下命令不会清空演示卷。模拟脚本使用本地业务快照，详情和结果口径见[架构与实验](V21_ENGINEERING.md)、[独立评测](V21_EVALUATION.md)。

```bash
py="$PWD/.run/venv/bin/python"
out=$(mktemp -d "$PWD/.run/reading.XXXXXX")
"$py" -m unittest assistant.test_v21 assistant.test_lessons assistant.arena21.test_protocol -v
"$py" -m assistant.lab21.business >"$out/venues.jsonl"
"$py" -m assistant.arena.verify_planner --output "$out/planner.jsonl"
"$py" -m assistant.lab21.context conversation >"$out/context.jsonl"
"$py" -m assistant.arena21 --audit evidence/v21/independent/first
"$py" -m assistant.arena21.decisions evidence/v21/independent/regression evidence/v21/local/regression
"$py" -m assistant.arena.audit evidence/v21/acceptance/arena --case sport-override
```

1. **先构造反例。** 从[业务探针](assistant/lab21/business.py)找出第 9、26、100、220 名对应的记录。若将支付校验移到前 8 家之后，哪一条先失败？再想一想第 200 位已经命中，为什么还要标记范围有限。
2. **手算一条路径。** 只有一次可抵扣两馆的卡。首日现金 60 元，次日 120 元，目标两次都去。逐日贪心先用卡会额外支付 120 元，先付现再用卡只需 60 元。若卡第二天恰好过期，再算一次。对照[独立穷举](assistant/arena/verify_planner.py)验证的是费用和场数。未来若加入通勤时间，构造一个当前剪枝失效的反例。
3. **读错题和漏判。** 在[首测](evidence/v21/independent/first/raw.jsonl)和[回归](evidence/v21/independent/regression/raw.jsonl)逐轮对照 `pass-soft` 和 `detour`。前者首选通过时还有超限备选，后者状态先错，若干轮后才影响结果。解释为何仅检查最后一句或只检查首选会漏报。
4. **辨别模型贡献。** 对照[原始动作](evidence/v21/local/regression/decisions.json)与[两店试验](evidence/v21/harness/skills-retest.jsonl)。复核一次只给单动作的请求、一次工具多选、一次门店多选、一次超时。给出各自分母。先比较开启与关闭技能的结果，再查看额外 Token。注意不同运行的用量不能简单拼成一组。
5. **检验知识支持。** 对照 [r-h19 与 r-h14 的逐条评审](evidence/v21/rag/reading.tsv) 和[三份生成草稿](evidence/v21/rag/drafts.jsonl)。对每个动作标出支持它的原句，分开记录「能定位」「支持问题」「可安全执行」。第三项需要现场专业判断。
6. **动手扩展一次。** 在单独目录冻结一组新题及期望，交换两家店的编号和距离，保持设施和费用不变。预先规定遇到超时、撤权和偏好冲突如何算分，再跑两次。保留首次原始记录，将任何看题后的重跑标为回归。不要更改本仓库的冻结集。

## 适合追问的工程问题

| 追问 | 回答应带出的证据或边界 |
|---|---|
| 用工作流能解决，为什么还要模型？ | 动态工具和确定性程序已经覆盖大多数已知路径。小模型可改写或补证，在口碑任务改变了门店选择，在联合任务仍忽略停车偏好。允许放弃模型的默认部署有实验依据 |
| 为什么不让模型直接选支付方式？ | 需要证明卡种、作用域、余额、期限、激活与总额同时满足。账本可枚举对照，生成文本无法提供同等可验证性 |
| 限制 200 家就能在两秒内答完吗？ | 每页、总轮次、整轮时间和转移次数分别有上限。SQL 需要排序，跨页有并发变更，串行分页叠加网络成本。达到上限应表达未知，不能证明无解 |
| 为什么不再堆框架或全量上下文？ | 能否单步复算动作、恢复冲突和核对用量比层数重要。28 轮试验能测消息字节和状态保留，尚未证明同等真实模型表现 |
| 工具成功是否就有足够信息？ | 营业和墙型不能证明有目标线路。价格复核与教材定位属于不同证据。举例说明顶绳原题为何保持失败 |
| 为何文档召回率高，回答却不可靠？ | 文档内多节含义不同，首位章节答非所问、遗漏第二意图或错误拼接都可能发生。直接查主题首章的消融揭示已知词典的贡献 |
| SQLite 何时不够用？ | 用[规模实验](V21_RAG.md)说明矩阵构建、热查、内存和并发复制成本。复制造出的 10 万段无法衡量真实语料的 Recall，改 ANN 还应测漏召回、更新和隔离 |
| 一次 MCP 失败会不会换身份重试？ | 公开工具只有三项。核对协议拒绝、按轮进程成本和授权读取的直连边界，不做未经许可的渠道切换 |
| 怎样区分记忆、经验与训练？ | 结构化会话、确认后偏好、合成案例档案和模型权重有不同生命周期。演示撤销授权、暂停偏好、删除偏好，观察实际工具调用 |
| 如何证明没有用评测题调到高分？ | 查冻结提交、首次原始记录、修复时间和同题复跑。共享仓库中的独立代理无法证明外部盲测，需保留这一限制 |
