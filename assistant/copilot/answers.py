"""Render cited passages and deterministic, verified Java facts, never model assertions."""

import re

from assistant.rag.guided import library
from assistant.runtime.answer import compose
from assistant.runtime.schema import Proposal

from .coaching import anchors, select
from .lessons import curriculum, prepare_goals, session
from .state import Previous

__all__ = ["explain_visit", "prepare_goals", "retrieve", "schedule", "teaching"]

UNSUPPORTED = re.compile(
    r"天气预报|康复处方|用药|诊疗|损伤|膝盖疼|疼痛|肌腱炎|断裂|伤病|治愈|赔付|保险理赔|临床|椎间盘|处方|确诊|诊断|韧带撕裂|用药|治疗方案|剂量|冠军|世界纪录|海拔|珠穆|论文|参考文献|比赛成绩|股票|天气|世界杯|医生|骨折|手术|食谱|配方|补剂|教练电话"
)


# Brand, price, stock and sales facts need a current commercial data source.
# A product name that matches an equipment chapter is insufficient evidence.
MARKET = re.compile(
    r"销量|销售(?:量|额)|市占率|市场份额|热销榜|卖得最好|卖了多少|畅销|出货量|销售排行"
    r"|(?:镁粉|岩鞋|粉袋|安全带|主绳|头盔|装备).*(?:标价|价格|现价|哪款最|库存|型号|品牌排行榜|首发|发售|多少钱)"
)


def retrieve(text, task, topics, hint, run=None, prefetched=None):
    """Separate practice from venue filters. Return only text directly from the index."""
    if UNSUPPORTED.search(text) or MARKET.search(text):
        return []
    query = hint or text
    focus = " ".join(topics)
    if task == "joint":
        # Preserve the relation between technique and wall in the original
        # utterance. Compact memory is only a fallback for elliptical turns.
        query = text if anchors(text) else focus or hint or text
    if task == "plan":
        return curriculum(text, topics, run)
    if task in ("knowledge", "joint") and re.search(
        "礼仪|礼貌|排队|插队|轮流|轮换|避让|交叉线路|共用落地|别人下方|喊解法|给(?:别人|同伴|朋友)(?:建议|提示)",
        text,
    ):
        # Shared-space conduct is separate from a lesson on landing technique.
        sections = []
        if re.search("建议|提示|解法|交流|提醒", text):
            sections.append("给建议前先询问")
        if re.search("排队|插队|轮流|轮换|礼仪|礼貌", text):
            sections.append("轮流尝试")
        if re.search("落地|交叉|避让|共用|别人下方|礼仪|礼貌", text):
            sections.extend(["检查交叉线路", "把空间留给攀爬者"])
        stages = [("manners", s) for s in sections[:3]]
    elif "旗式" in query:
        stages = [
            ("flag", "识别旗式"),
            ("flag", "交叉旗式" if task == "joint" else "侧向伸腿"),
            ("flag", "什么时候换方法"),
        ]
    elif re.search("不(?:想|要|练).{0,2}小脚点", text):
        stages = [("balance", "静态平衡的三点支撑练习"), ("balance", "悬停检查")]
    elif re.search("小脚点|不敢踩|脚尖站不住|精准踩点", query) and not re.search(
        "不(?:想|要|练).{0,2}小脚点", text
    ):
        stages = [
            ("tiny", "看清受力边"),
            ("tiny", "不敢踩小脚点时渐进加载"),
            ("silent", "悬停再落脚"),
            ("tiny", "怎样选训练场地") if task == "joint" else ("slab", "小脚点与平面"),
        ]
    elif (
        task == "joint"
        and re.search("平衡|脚法|重心", query)
        and not any(
            doc not in {"balance", "weight", "drill", "vertical", "slab"}
            for doc, _ in anchors(query)
        )
    ):
        stages = [
            ("balance", "静态平衡的三点支撑练习"),
            ("slab", "练习静态平衡"),
            ("vertical", "静态与精准"),
        ]
    else:
        return select(
            text if task == "knowledge" else query,
            previous=focus,
            hint=hint,
            prefetched=prefetched,
            trace=run.trace if run else None,
        )
    # Directed skill steps reuse the same chapter snapshot, so repeated
    # singleton lookups need neither ONNX inference nor a model request.
    lib = library()
    return [row for doc, section in stages if (row := lib.chapter(doc, section))]


def teaching(run):
    if not run.citations:
        return "知识库里没有足够依据，无法可靠回答这部分问题。"
    grade = run.plan.grade
    intro = ""
    if len(run.citations) > 1:
        intro = (
            "先看"
            + run.citations[0]["section"]
            + "，再参考"
            + run.citations[1]["section"]
            + "。"
        )
    if re.search("不敢|踩不|滑|掉脚|总是", run.turn.message):
        intro = (
            f"按你提到的 {grade} 水平，" if grade else ""
        ) + "先在可控的易线上观察。下面是可能的原因和练法，仅凭描述不能确定是哪一项。"
    if run.trace.get("groundingDetail", {}).get("unresolved"):
        intro += "有些要点缺少直接依据，以下只列有资料的部分。"
    intro += "教材仅供演示，未经专业审核。"
    paragraphs = [
        f"{hit['section']} [{i}]\n{hit['text']}"
        for i, hit in enumerate(run.citations, 1)
    ]
    return "\n\n".join([intro, *paragraphs])


def explain_visit(run):
    f = run.days[0]
    v = run.visits[0]
    proposal = Proposal(
        decision="recommend", shopId=v.shop, priority=[], missing=None, wording=""
    )
    answer, shop, cards = compose(f, proposal, run.trace)
    run.shop = shop
    by_id = {visit.shop: visit for visit in run.visits}
    for card in cards:
        card.update(by_id[card["id"]].quote())
    run.candidates = (
        cards[:1] if re.search("只.{0,4}一家|只.{0,4}一个", run.turn.message) else cards
    )
    if v.expires:
        left = f"，本场后预计还剩 {v.remaining} 次" if v.remaining is not None else ""
        answer += f"\n预计用{v.payment}{left}，预计有效至 {v.expires:%Y-%m-%d %H:%M}。仅模拟用卡。"
    elif f.memory.pay == "prefer" and run.read_passes:
        answer += "\n这家馆没有适用的已查权益，按单次票计算。"
    answer += f"\n本次预计新增 {v.cost} 元。"
    if run.task == "joint" or run.citations:
        answer += "\n\n" + teaching(run)
    return answer


def schedule(run):
    m = run.turn.memory
    sessions = []
    remembered = []
    changes = []
    for i, v in enumerate(run.visits):
        item = v.describe()
        session(run, v, i, item)
        sessions.append(item)
        ref = Previous(
            slot=v.choices.slot,
            shop=v.shop,
            wall=item["wallId"],
            payment=v.payment,
            exercise_id=item["citationId"] if m.lesson_goals else None,
        )
        remembered.append(ref)
        if i < len(m.previous_plan):
            old = m.previous_plan[i]
            details = []
            if old.slot != ref.slot:
                details.append(f"从 {old.slot.label()} 改到 {ref.slot.label()}")
            if old.shop != ref.shop or old.wall != ref.wall:
                details.append(f"按新条件和可用墙区改到{item['shop']}的{item['wall']}")
            if old.exercise_id != ref.exercise_id:
                details.append(f"练习调整为{item['goal']} · {item['topic']}")
            if old.payment != ref.payment:
                details.append(f"按最新可用权益从{old.payment}改用{ref.payment}")
            if details:
                changes.append(f"第 {i + 1} 场" + "，".join(details))
    if m.previous_plan and not changes:
        changes.append("已复查各日场馆与费用，原时段、场地和支付方式仍可行。")
    if m.previous_plan and len(m.previous_plan) != len(sessions):
        changes.append(f"可行场次由 {len(m.previous_plan)} 调整为 {len(sessions)}。")
    total = sum(s["cost"] for s in sessions)
    if m.previous_plan and m.quoted_total is not None and m.quoted_total != total:
        changes.append(
            f"按本轮票价、场次和可用权益重算，新增费用由 {m.quoted_total} 元变为 {total} 元。"
        )
    m.quoted_total = total
    m.previous_plan = remembered
    spare = [
        f.slot.label()
        for f in run.days
        if f.slot not in [v.slot for v in remembered] and f.ranked
    ]
    alternatives = ["可改到 " + d + "，改期后需重算费用。" for d in spare[:2]]
    if not alternatives:
        alternatives = ["可以指定某一场改期，或调整总预算后重新查询。"]
    run.schedule = {
        "sessions": sessions,
        "total": total,
        "budget": m.total,
        "changes": changes,
        "alternatives": alternatives,
    }
    limit = f" / 总预算 {m.total} 元" if m.total is not None else "，未设总预算"
    used = sum(s["payment"] != "单次票" for s in sessions)
    body = f"安排 {len(sessions)} 场，预计新增 {total} 元{limit}。"
    if used:
        body += f"其中 {used} 场模拟使用已有权益。"
    elif run.read_passes:
        body += "已逐日核对票夹，当前方案按单次票计费。"
    body += "\n按入场时间和当前排期估算，不购票、不扣次。墙型来自商家标注，无法保证具体等级线路。"
    for i, source in enumerate(run.citations, 1):
        if source["doc_id"] == "recovery":
            body += f"\n{source['text']} [{i}]"
    unavailable = [
        str(i) for i, item in enumerate(sessions, 1) if not item["supported"]
    ]
    if unavailable and run.citations:
        body += "第" + "、".join(unavailable) + "场缺少适用教材，只保留到馆信息。"
    if run.citations:
        body += "\n练习来自未经专业审核的演示教材，先确认现场环境和保护条件。"
    if not run.citations:
        body += "\n暂无适用的训练资料，日程只供选馆。"
    return body
