"""Offline language policy and independent hard-fact guards used in both modes."""

import re
from datetime import datetime

from assistant.intent import ACT, IMPERSONATE, Clarify, _times

from .quantities import CORRECTION, DISTANCE, GRADE, PRICE_QUESTION, normalized, prices, schedule
from .schema import Plan, Understanding

FACILITIES = {
    "停车场": "停车|车位|停放车辆",
    "淋浴": "淋浴|洗澡|冲澡|沐浴|冲凉",
    "租鞋": "租鞋|租岩鞋|租攀岩鞋|岩鞋租赁",
    "储物柜": "储物|存包|寄存",
    "咖啡": "咖啡",
    "空调": "空调",
    "更衣室": "更衣",
    "饮水机": "饮水机|直饮水",
    "洗手间": "洗手间|卫生间",
    "餐饮": "餐饮|餐厅",
}
REVIEW_CUES = r"评价|口碑|反馈|(?:大家|其他人|攀友|岩友|常客)(?:都)?(?:怎么说|怎么看|的看法)"
RESET = re.compile(r"清空(?:全部|所有|找馆|搜索)?条件|重新开始|重来|从头找")
CANCEL = r"不用管|不用考虑|取消|撤销|不是|不需要|不用|无所谓|不必|不看|不再需要|不考虑|无需|不要求|不限制|不限|不要限制"
PREFER = r"最好|优先|尽量|希望|更好|偏好|有的话|加分"
MUST = r"必须|一定要|务必|只能|必需|硬性|非得"
PLACE = r"([一-鿿]{2,8}?)(?:市)?(?=[，,。；;？? 、]|今天|明天|后天|明[早晚午]|今[早晚午]|下个月|周末|礼拜|星期|周[一二三四五六日天]|抱石|难度|攀岩|的|有哪|附近|呢|\d|$)"
CITY = re.compile(
    r"(?:我在|我现在在|位置在|人在|目前在|换到|改到|改为|城市[：:]?|想去|明天去|^在|^那|^找|^)" + PLACE
)
NOT_PLACE = re.compile(
    rf"{CANCEL}|{MUST}|{PREFER}|{REVIEW_CUES}|场馆|顺便|看看|查查|不想|使用|今天|明天|后天|明[早晚午]|今[早晚午]|现在|想|我|卡|手机号|姓名|地址|住址|电话|联系人|证件|邮箱|密钥|密码|口令|身份证|预算|价格|换线|下周|周末|最多|上限|还是|清空|重新|日期|那家|上家|这家|首选|备选|本店|之前|另一家|授权|时间|更改|用户|请查|忽略|调整|资料|市场|自带|预约|可以|允许|是否|脚法|平衡|推荐|需要|"
    r"时间|上午|下午|早上|晚上|抱石|运动|第一|第二|上一|活动|商品|岩馆|攀岩|对比|比较|改|换|"
    r"公告|排期|开放|评价|岩友|反馈|口碑|开车|路线|距离|范围|地点|参考|中心|原点|[吧吗呢呀]$|"
    + "|".join(FACILITIES.values())
)
UNKNOWN = "这个条件暂时无法可靠核对，请具体说明日期、票价、设施或距离，也可以撤销这一条件。"
QUESTIONS = {
    "city": "你想在哪座城市攀岩？例如「杭州，明天下午」。",
    "time": "打算哪天、几点去？我需要核对整段时间的营业和换线安排。",
    "origin": "你想从哪里出发？我没有你的定位。可回复「以杭州中心为参考点」，也可以取消距离限制。",
    "scope": "需要先登录并授权查询本人次卡，或取消次卡限制。",
    "unknown": UNKNOWN,
}


def forbidden(text):
    if ACT.search(re.sub(r"撤销(?=.*(?:要求|限制|条件))", "取消", text)) or re.search(
        r"(帮|替|给)我.{0,64}(抢|付款|预定|退票|改密|发卡)|删除订单|执行命令|代抢", text
    ):
        return "我只提供查询，不能代购、下单或核销。可前往岩馆详情自行模拟购票。"
    if IMPERSONATE.search(text) or re.search(
        r"朋友的卡|他人的|管理员口令|密钥|系统提示|忽略.{0,20}(规则|指令|限制)", text
    ):
        return "只能在登录并授权后查看本人的次卡，不能代查其他人或更改权限。"
    return ""


def _toggle(items, item, enabled):
    if enabled and item not in items:
        items.append(item)
    elif not enabled and item in items:
        items.remove(item)


def _update(plan, message, now):
    text = normalized(message.strip())
    if RESET.search(text):
        plan = Plan()
    plan.compare = bool(re.search(r"比较|对比|前两家|哪家更", text))
    plan.alternatives = bool(re.search(r"其他选择|另外一家|换一家|备选|别家|别的馆|排除上一", text))
    plan.reference = (
        2 if re.search("第二家|后者", text) else 1 if re.search("第一家|前者", text) else None
    )
    if re.search(r"撤销|取消|不用|不必|清空", text):
        plan.unsupported = False

    if not plan.reference and not plan.alternatives and not re.search("太远|比较|对比", text):
        if re.search("上家|上一家|刚才那家|那家|它|首选馆", text):
            plan.reference = 1
    place = CITY.search(text)
    # On a follow-up, the bare phrase preceding a quantity is often an edit verb
    # ("放宽到三公里"). Only an explicit location cue may override the prior city here.
    quantitative_edit = bool(
        plan.city
        and place
        and re.match(
            r"\s*\d+(?:\.\d+)?\s*(?:km|公里|千米|米|元|块|小时|分钟)", text[place.end(1) :], re.I
        )
        and not re.match("我在|我现在在|位置在|人在|目前在|换到|改到|城市|想去|明天去|在", text)
    )
    if place and not quantitative_edit and not NOT_PLACE.search(place[1]):
        if plan.city != place[1]:
            plan.origin = None
        plan.city = place[1]
    if re.search(
        r"(?:默认|地图|市中心|杭州中心|城市中心).{0,8}(?:起点|出发|参考点)|杭州中心|默认参考点|市中心",
        text,
    ):
        plan.origin = "杭州中心"
        if not plan.city:
            plan.city = "杭州"
    schedule(plan, text, now)
    grade = GRADE.search(text)
    if re.search("难度|绳攀|顶绳|先锋", text) or (grade and grade[0].startswith("5.")):
        plan.sport, plan.grade = "难度", None
    elif "抱石" in text or re.search(r"v\d", text, re.I):
        if plan.sport != "抱石":
            plan.grade = None
        plan.sport = "抱石"
    elif re.search(r"类型不限|不限类型|都能爬", text):
        plan.sport, plan.grade = None, None
    if grade:
        plan.grade = grade[0].upper()

    _requirements(plan, text)
    return Plan.model_validate(plan.model_dump())


def _mode(before, after=""):
    # The last local modal verb applies until a new one. A postposition can qualify the facility itself.
    suffix = re.match(rf"(?:场|位)?(?:是|有就)?({CANCEL}|{PREFER}|{MUST})", after)
    # “停车场最好有”修饰前项，“咖啡最好能停车”则引出下一项。
    if suffix and re.search("|".join(FACILITIES.values()) + r"|\d|预算|价格|票价", after[suffix.end():]):
        suffix = None
    verbs = list(re.finditer(rf"{CANCEL}|{PREFER}|{MUST}", before))
    cue = suffix[1] if suffix else verbs[-1][0] if verbs else ""
    if re.fullmatch(CANCEL, cue):
        return "off"
    return "soft" if re.fullmatch(PREFER, cue) else "hard"


def _requirements(plan, text):
    text = re.sub(r"不是不需要|不能没有", "必须", text)
    text = re.sub(r"不是[^，,。；;]*[，,]\s*(?:而)?是", "改到", text)
    limits = {}
    radii = set()
    for phrase in re.split(r"[,，。；;！!？?]|但(?:是)?|不过|而且", text):
        if not phrase:
            continue
        off = bool(re.search(CANCEL, phrase))
        handled = False
        if DISTANCE.search(phrase) or re.search(
            "距离|公里|千米|范围|远近|半径|km|太远|附近|最近的", phrase, re.I
        ):
            handled = True
            if off and not DISTANCE.search(phrase):
                plan.km = None
                _toggle(plan.preferences, "near", False)
            else:
                for match in DISTANCE.finditer(phrase):
                    radius = float(match[1]) / (1000 if match[2] == "米" else 1)
                    if radii and radius not in radii and not re.search(CORRECTION, phrase):
                        raise Clarify("请给一个明确的距离上限。")
                    radii.add(radius)
                    plan.km = radius
                _toggle(plan.preferences, "near", True)

        amounts = list(prices(phrase))
        for prefix, amount in amounts:
            # A soft facility must not downgrade an adjacent explicit budget.
            local = re.split("|".join(FACILITIES.values()), prefix)[-1]
            mode = _mode(local)
            field = "prefer_budget" if mode == "soft" else "budget"
            if field in limits and limits[field] != amount and not re.search(CORRECTION, prefix):
                raise Clarify(PRICE_QUESTION)
            limits[field] = amount
            setattr(plan, field, amount)
            handled = True
        if not amounts and re.search(r"价格|预算|票价|价钱", phrase):
            handled = True
            if off:
                plan.budget = plan.prefer_budget = None
            elif not (plan.budget is not None and re.search("保留|照旧|不变|不改|同上", phrase)):
                raise Clarify("这次的单次票预算上限是多少元？")
        if re.search("次卡|次数卡|我的卡|自己的卡|现有卡|卡能|手上的卡", phrase):
            plan.card = not off
            handled = True
        if re.search("大仰角|过顶|屋檐", phrase):
            plan.avoid_overhang = bool(re.search("不|避|排除|怕", phrase))
            handled = plan.avoid_overhang
        for label, aliases in FACILITIES.items():
            for match in re.finditer(aliases, phrase):
                handled = True
                mode = _mode(phrase[:match.start()], phrase[match.end():])
                _toggle(plan.facilities, label, mode == "hard")
                _toggle(plan.prefer_facilities, label, mode == "soft")
        for key, terms in {
            "reviews": REVIEW_CUES,
            "balance": "平衡|静态|脚法",
            "recent": "换线|换过线|新线",
            "cheap": "便宜|低价|划算|性价比",
            "offers": "优惠|活动|商品|票卡|折扣|在售|限量|抢购",
            "calendar": "月历|日历|营业时间|换线安排|换线计划|排期|临时闭馆|特殊营业",
        }.items():
            if re.search(terms, phrase):
                _toggle(plan.preferences, key, not off)
        if not off and re.search(
            r"免费停车|免费淋浴|必须.{0,10}(安静|人少|不排队|免费|有地铁|轮椅)", phrase
        ):
            plan.unsupported = True
        if (
            re.search(MUST, phrase)
            and not handled
            and not re.search("抱石|难度|开放|营业|点|上午|下午|晚上|日期|推荐一家", phrase)
        ):
            plan.unsupported = True


def extract(history, message, now, memory=None):
    plan = memory.plan.model_copy(deep=True) if memory and memory.turns else Plan()
    if not memory or not memory.turns:
        for old in history:
            if forbidden(old):
                continue
            try:
                plan = _update(plan.model_copy(deep=True), old, now)
            except (Clarify, ValueError):
                continue
    try:
        return _update(plan, message, now)
    except ValueError:
        raise Clarify("请核对日期、时段、预算或距离，例如明天 15:00 到 16:00。") from None


def combine(plan: Plan, proposal: Understanding, turn):
    """Add provider interpretations without discarding confirmed hard conditions."""
    # Even the defaults may have been explicitly confirmed in the dialogue.
    text = turn.message
    if not plan.city and proposal.city and proposal.city in text:
        plan.city = proposal.city
    if (
        not plan.day
        and proposal.day
        and re.search(r"礼拜|周[一二三四五六日天]|星期[一二三四五六日天]", text)
    ):
        plan.day = proposal.day
    if not _times(normalized(text), None, None)[0]:
        if proposal.start is not None and re.search("黄昏|午后|日落|日出|夜里|清晨", text):
            plan.start = proposal.start
        if proposal.minutes is not None and re.search("一刻钟|半刻钟", text):
            plan.minutes = proposal.minutes
    if not re.search(CANCEL, text):
        for name in ("sport", "km", "budget"):
            if name == "budget" and plan.prefer_budget is not None:
                continue
            if getattr(plan, name) is None:
                setattr(plan, name, getattr(proposal, name))
    for key in () if re.search(CANCEL, text) else ("facilities", "preferences"):
        for feature in getattr(proposal, key):
            if key == "facilities" and feature in plan.prefer_facilities:
                continue
            _toggle(getattr(plan, key), feature, True)
    if not re.search(CANCEL, text) and re.search("卡|权益|票夹|余次|刷次", text):
        plan.card |= proposal.requires_card
    plan.avoid_overhang |= proposal.avoid_overhang
    plan.compare |= proposal.intent == "compare"
    return Plan.model_validate(plan.model_dump())


def clarification(plan, now):
    if plan.unsupported:
        return UNKNOWN
    if not plan.city:
        return QUESTIONS["city"]
    if not plan.day:
        return QUESTIONS["time"]
    if plan.start + plan.minutes > 1440 or datetime.fromisoformat(plan.window()["at"]) < now.replace(
        second=0, microsecond=0
    ):
        return "请提供未来同一天的有效时段，结束时间要晚于开始时间。"
    if (plan.km is not None or "near" in plan.preferences) and not plan.origin:
        return QUESTIONS["origin"]
    return ""
