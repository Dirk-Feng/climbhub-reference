"""Render only server evidence. Never interpolate an unchecked model assertion."""

import re

from assistant.facts import _label

from .constraints import QUESTIONS
from .schema import Fault
from .tools import matches_balance


def _card(shop, wall, plan, facts):
    reasons = []
    if facts.recent(wall):
        reasons.append("近 7 天内已换线")
    if "balance" in plan.preferences and matches_balance(wall):
        reasons.append("商家标注平衡相关墙型")
    if plan.facilities:
        reasons.append("、".join(plan.facilities))
    if plan.card:
        reasons.append("可用次卡")
    return {
        "id": shop.id,
        "name": _label(shop.name),
        "price": shop.minPrice,
        "distanceKm": shop.distanceKm,
        "wall": _label(wall.name),
        "sport": wall.sport,
        "hours": shop.hours,
        "reason": " · ".join(reasons) or "目标时段计划可用",
    }


def _opening(wording, name, reason):
    # The model assembles its own sentence with two citation slots and grammatical connectors.
    if (
        wording
        and wording.count("{venue}") == 1
        and wording.count("{reason}") == 1
        and len(wording) <= 80
    ):
        rest = re.sub(
            r"\{venue\}|\{reason\}|结合你的偏好|考虑到|更推荐|我会选择|因此|首选|就这次练习而言|"
            r"因为|建议去|我|，|。|、| |倾向于|这一趟|优先考虑|出于|选择|可以看看|推荐|主要是|更适合",
            "",
            wording,
        )
        if not rest:
            return wording.replace("{venue}", f"「{name}」").replace("{reason}", reason)
    return ""


def compose(facts, proposal, trace):
    p = facts.plan
    if proposal.decision == "clarify":
        return QUESTIONS[proposal.missing or "unknown"], None, []
    if not facts.ready(proposal.shopId):
        raise Fault("incomplete")
    label = f"{p.city} · 北京时间 {p.day} {p.window()['at'][-5:]}–{p.window()['until'][-5:]}"
    if facts.truncated:
        label += f"（仅核对距离最近的 {len(facts.venues)} 家）"
    if not facts.ranked:
        reasons = "、".join(f"{key} {n} 家" for key, n in facts.excluded.items())
        reason = reasons or ("参考点距离范围内没有公开馆" if p.km else "未找到公开岩馆")
        conclusion = "已查范围内未找到，无法确认其余场馆" if facts.truncated else "没有符合全部条件的馆"
        return f"{label}\n{conclusion}。{reason}。可以调整时段或放宽条件。", None, []
    if proposal.decision != "recommend":
        raise Fault("conflict")
    shop, wall = facts.pair(proposal.shopId)
    if facts.check(shop)[0]:
        raise Fault("conflict")
    selected = _card(shop, wall, p, facts)
    cards = [selected] + [_card(s, w, p, facts) for s, w in facts.ranked if s.id != shop.id][:2]
    trace["evidence"] = [selected["reason"], "整段营业和墙区已复核"]
    opening = _opening(proposal.wording, selected["name"], selected["reason"])
    if proposal.wording and not opening:
        trace["fallback"] = "unverified_wording"
    title = opening or f"首选「{selected['name']}」。"
    distance = f"距杭州中心参考点 {shop.distanceKm:g} 公里"
    if p.km:
        distance += f"，在 {p.km:g} 公里内"
    evidence = {
        "time": label,
        "venue": f"{title}整段时间计划营业，{wall.sport}区「{selected['wall']}」计划开放。",
        "price": ("单次票价未知" if shop.minPrice is None else f"单次票 {shop.minPrice} 元起")
        + (f"，在 {p.budget} 元预算内" if p.budget is not None else "")
        + "。"
        + distance
        + "。",
    }
    if p.prefer_budget is not None:
        meets = shop.minPrice is not None and shop.minPrice <= p.prefer_budget
        evidence["price"] += (
            f"符合你希望的 {p.prefer_budget} 元以内。" if meets
            else f"未达到或无法确认 {p.prefer_budget} 元的偏好价，按其余条件推荐。"
        )
    if p.facilities or p.prefer_facilities:
        present = [name for name in p.facilities + p.prefer_facilities if name in shop.facilities]
        evidence["facilities"] = (
            "已标注设施有" + "、".join(present) + "。" if present else "尚未标注偏好的设施。"
        )
    if p.card:
        available = facts.passes[shop.id]
        evidence["access"] = (
            f"按入场时间核对，你有可用次卡，其中一张还剩 {available.remaining} 次，"
            f"当前截止时间为 {available.expiresAt:%Y-%m-%d %H:%M}。"
        )
    if wall.lastReset:
        when = "近 7 天内已换线" if facts.recent(wall) else "上次换线已超过 7 天"
        evidence["reset"] = f"{when}，完成于 {wall.lastReset:%Y-%m-%d %H:%M}。"
    elif "recent" in p.preferences:
        evidence["reset"] = "暂时查不到已完成的换线记录。"
    if facts.excluded["换线"]:
        evidence["reset"] = (
            evidence.get("reset", "")
            + f"另有 {facts.excluded['换线']} 家虽计划营业，但目标墙区这时在换线，已排除。"
        )
    if group := facts.samples.get(shop.id):
        evidence["feedback"] = (
            f"{wall.sport} {p.grade or '全部'} 水平岩友的有效评价有 {group['samples']} 条，"
            f"其中 {group['balance']} 条标注「静态平衡」。"
        )
    if data := facts.market.get(shop.id):
        minimum = f"，最低 {data['lowest']} 元" if data["active"] else ""
        evidence["market"] = (
            f"各查前 20 项，当前可售票卡 {data['available']} 种，活动进行中 {data['active']} 场"
            f"{minimum}，预告 {data['upcoming']} 场。活动资格与余量以商城确认为准。"
        )
    if data := facts.calendar.get(shop.id):
        source = "特殊日期" if data["special"] else "周模板"
        evidence["schedule"] = f"{source}时段 {'、'.join(data['hours'])}。" + "".join(
            f"{e['kind']} {e['start']} 至 {e['end']}。" for e in data["events"]
        )
    if p.compare:
        if len(cards) > 1:
            other = cards[1]
            other_price = f"{other['price']} 元起" if other["price"] is not None else "价未知"
            evidence["comparison"] = (
                f"对比「{other['name']}」的单次票{other_price}，距同一参考点 {other['distanceKm']:g} 公里。"
                f"本次优先依据为{selected['reason']}和参考距离。"
            )
        else:
            evidence["comparison"] = "另一个候选当前无法同时满足硬条件，未作双馆比较。"
    if p.alternatives:
        evidence["comparison"] = "已按假设排除上一家，未将假设记作真实换线。"
    caution = ""
    if "balance" in p.preferences:
        caution = (
            "商家标注的墙型适合尝试平衡练习。" if matches_balance(wall) else "缺少适合平衡的墙型标注。"
        )
    requested = (f"适合 {p.grade} 的" if p.grade else "") + (
        "静态平衡" if "balance" in p.preferences else ""
    )
    evidence["limits"] = (
        f"{caution}没有逐条线路数据，不能保证有{requested or '特定'}线路。以上为排期，出发前请确认现场情况。"
    )
    # A model may rearrange evidence but cannot suppress uncertainty, rejected conditions or identity checks.
    order = dict.fromkeys([*proposal.priority, *evidence])
    return "\n".join(evidence[k] for k in order if k in evidence), shop.id, cards
