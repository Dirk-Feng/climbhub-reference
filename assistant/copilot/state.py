"""Conversation state is a list of constraints and references, never an authorization."""

import re
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import Field

from assistant.intent import PERIOD, RANGE, SINGLE, Clarify, _times
from assistant.runtime.constraints import clarification, extract
from assistant.runtime.quantities import GRADE, normalized, prices
from assistant.runtime.schema import (
    Grade, City,
    Identifier,
    Memory,
    Money,
    Plan,
    Sport,
    Strict,
)
from assistant.runtime.schema import Turn as BaseTurn


class Profile(Strict):
    city: City | None = None
    enabled: bool = False
    grade: Grade | None = None
    sport: Sport | None = None
    goal: str | None = Field(None, max_length=60)
    wall: str | None = Field(None, max_length=60)
    availability: str | None = Field(None, max_length=60)
    avoidOverhang: bool = False
    parking: bool = False
    budget: Money | None = None


class Slot(Strict):
    day: date
    start: int = Field(ge=0, lt=1440)
    minutes: int = Field(60, ge=1, le=1440)

    def bind(self, plan):
        return plan.model_copy(update=self.model_dump())

    def label(self):
        w = self.bind(Plan()).window()
        return w["at"].replace("T", " ") + "–" + w["until"][-5:]


class Previous(Strict):
    slot: Slot
    shop: Identifier
    wall: Identifier
    exercise_id: str | None = Field(None, max_length=100)
    payment: Literal["次卡", "时间卡", "单次票", "已有单次票"]


class Summary(Memory):
    task: Literal["knowledge", "joint", "plan", "search"] | None = None
    lesson_goals: list[str] = Field(default_factory=list, max_length=7)
    topics: list[str] = Field(default_factory=list, max_length=8)
    windows: list[Slot] = Field(default_factory=list, max_length=7)
    minimum: int = Field(1, ge=1, le=7)
    maximum: int = Field(1, ge=1, le=7)
    total: Money | None = None
    extra_limit: Money | None = None
    pay: Literal["off", "prefer", "required"] = "off"
    kind: Literal["COUNT", "TIME", "SINGLE", "ANY"] = "ANY"
    quoted_total: int | None = Field(None, ge=0, le=7000000)
    previous_plan: list[Previous] = Field(default_factory=list, max_length=7)
    wall_type: str | None = Field(None, max_length=12)
    ignore: list[Literal["budget", "parking", "wall", "sport"]] = Field(
        default_factory=list, max_length=4
    )
    feedback: int = Field(0, ge=0, le=3)


class Turn(BaseTurn):
    memory: Summary = Field(default_factory=Summary)
    strategy: Literal["dynamic", "full", "discover"] = "dynamic"
    profile: Profile = Field(default_factory=Profile)


NUM = "一二三四五六七八九"


def number(s):
    return int(s) if s.isdigit() else NUM.index(s.replace("两", "二")) + 1


DATE = re.compile(
    r"(?:(?:这|本|下)?(?:周|星期|礼拜)[一二三四五六日天末])|今天|明天|后天|[今明][晚早午]|\d{4}-\d{1,2}-\d{1,2}"
)
COUNT = re.compile(
    r"(?<![第\d])([一二两三四五六七八九\d])(?:\s*(?:到|至|[-~–]|或)?\s*([一二两三四五六七八九\d]))?\s*(?:次|场)(?!卡|票)"
)
EDIT = re.compile(r"第([一二两三四五六七\d])(?:次|场)")
TECH = re.compile(
    "摩擦踩点|摩擦踩|抹墙|蹭墙|馒头点|圆滑点|倒脚|脚点交接|静音脚|镁粉|粉袋|小脚点|脚点|脚法|精准踩点|圆包|捏点|小边|指边|捏握|侧拉|旗式|岩鞋|热身|恢复|开门|攀岩鞋|装备|礼仪|定线|抱石垫|安静脚|踩点|落脚|平衡|缓板|重心|髋|横移|仰角|热身|恢复|张力|读线|掉脚|耐力|发力|摆荡|侧身|压脚|落地|换脚|冲V[0-9]+|技巧|训练|拉伸|动作|静态|动态|新手"
)
# Normalize only the benefit noun in the V1 parser projection. Its card boolean
# cannot represent instrument types or modality. Keep that decision in Summary.
CARD_TYPES = {
    "COUNT": r"次数卡|计次卡|次卡|次票包|次券|次包|刷次",
    "TIME": r"时间卡|期限卡|时长卡|月卡|季卡|年卡|周卡|畅爬卡|不限次卡",
    "SINGLE": r"(?:已有|现有|我有的?|我的|手里(?:的)?|票夹[里中]的?|已买的?|买过的)(?:那张|的)?单次[票券]|单次票券",
    "ANY": r"(?:手[里上中]|兜里|票夹里)(?:已经|还)?有[票卡]|已有票卡|现有票卡|用卡|我的卡|自己的卡|现有卡|已有卡|手上的卡|我的票|票夹|已有票|权益|卡券|余次|刷卡|票卡抵|票卡能用",
}
CARD = re.compile("|".join(f"(?P<{k}>{words})" for k, words in CARD_TYPES.items()))
PAY_LABEL = {
    "COUNT": "次卡",
    "TIME": "时间卡",
    "SINGLE": "已有单次票",
    "ANY": "已有票卡",
}
CARD_OFF = re.compile(
    r"不必|不用|取消|撤销|不查|不考虑|不要求|无需|去掉|解除|别用|不想用|不再用|放宽|不要限制|不限制|不限定|不强求|不需要"
)
CARD_SOFT = re.compile(
    r"最好|优先|尽量|能否|可以用|如果能|能用就|能刷就|希望|倾向|首选|优选|用不了.{0,4}(?:也行|再买|自费)"
)
CARD_HARD = re.compile(
    r"只(?:能|想|去|接受|考虑|选|使用|用|刷|找)|必须|一定|务必|非得|仅|限用|才去"
)


def update_payment(m, text):
    # Process local clauses in order so an edit does not inherit e.g. 优先停车.
    for part in re.split(r"[,，。；;！!？?]|但是|不过", text):
        matches = list(CARD.finditer(part))
        if not matches:
            if re.search(
                r"改成自费|改为自费|直接自费|只买单次票|不看卡|取消卡种要求|取消卡券限制",
                part,
            ):
                m.pay, m.kind = "off", "ANY"
            continue
        if (
            m.pay != "off"
            and re.search("余次|变了|用完|余额", part)
            and not re.search("改|换|取消|必须|只用|优先", part)
        ):
            continue
        target = next(
            (h for h in reversed(matches) if h.lastgroup != "ANY"), matches[-1]
        )
        before, after = part[: target.start()], part[target.end() :]
        local = re.split(
            r"停车场?|车位|淋浴|洗澡|储物柜|咖啡|空调|预算|元|换线|便宜|离我近|而是|换成|改为|改成",
            before,
        )[-1]
        cues = sorted(
            (
                (h.start(), key)
                for key, rx in (
                    ("off", CARD_OFF),
                    ("prefer", CARD_SOFT),
                    ("required", CARD_HARD),
                )
                for h in rx.finditer(local)
            )
        )
        pay = cues[-1][1] if cues else "required"
        if target[0] == "用卡" and re.search("不(?:再)?$|无须$|不使$", before):
            pay = "off"
        if re.match(
            "优先|最好|能用就|用不了.{0,4}(?:也行|自费)", after
        ) and not re.search("停车|淋浴|咖啡|换线", after):
            pay = "prefer"
        if re.match(
            "(?:的)?(?:条件|要求|限制)?(?:取消|不再需要|不用了|算了|无所谓|不限)", after
        ):
            pay = "off"
        if (
            re.search(r"(?:改用|换成|改成|改为|换用)$", before)
            and not cues
            and m.pay != "off"
        ):
            pay = m.pay
        if re.search(
            r"(?:取消|撤销|去掉|不再要求|解除)(?:只|必须|只能|仅|优先|使用|用|刷|已有|本人|我的|现有|的)*$",
            before,
        ):
            pay = "off"
        if re.match(r"(?:就|可)?(?:尽量|优先|能用就)", after):
            pay = "prefer"
        kind = target.lastgroup
        if len(
            {match.lastgroup for match in matches if match.lastgroup != "ANY"}
        ) > 1 and re.search("或者|或是|或|都行|均可", part):
            raise Clarify("请指定一种票卡，或说「已有票卡都行」。")
        if (
            kind == "ANY"
            and m.kind != "ANY"
            and re.search("用卡条件不变|沿用|照旧", part)
        ):
            continue
        m.pay, m.kind = pay, kind if pay != "off" else "ANY"
        m.pending_card = False


REVOKE = re.compile(
    r"(?:撤回|撤销|收回|取消|不再?|停止|拒绝)(?:本次|本人|查询?|读取|访问|我的|票夹|查卡|票卡|权益|卡券|的){0,6}授权|(?:不再|不要再?|别(?!人)再?|停止|拒绝|禁止|不允许|不想).{0,6}(?:查询?|使用|读取|访问|调取|用).{0,8}(?:卡|票夹|权益)"
)
CLEAR_BUDGET = re.compile(
    r"(?:取消|撤销|不限|去掉|不设|不考虑|不要|放开|忽略).{0,5}(?:预算|价格|票价)|预算.{0,3}(?:不限|取消|随意|不限制)"
)
WALL = re.compile("大仰角|缓板|垂壁|直壁|仰角|先锋|顶绳")
NEG = re.compile("避开|讨厌|不想|不太喜欢|不爱|不喜欢|不要|怕|排除")


def negated(text, match):
    return bool(
        re.search(
            r"(?:"
            + NEG.pattern
            + r")(?:再|去|选|练习?|爬|在|用|带|有|很|太|的|大){0,4}$",
            text[: match.start()],
        )
    )


def focus_terms(text):
    text = text.replace(" ", "")
    return list(
        dict.fromkeys(hit[0] for hit in TECH.finditer(text) if not negated(text, hit))
    )


def profile_draft(text):
    draft = {"enabled": True}
    if city := re.search(r"(?:常驻(?:城市)?|居住在|我在|住在)(?:是|为|在|[：:])?([一-鿿]{2,8}?)(?:市)?(?=，|。|,|、|抱石|$)", text):
        draft["city"] = city[1]
    if grade := GRADE.search(text):
        draft["grade"] = grade[0].upper()
    if re.search("抱石|[vV]\\d", text):
        draft["sport"] = "抱石"
    elif re.search("顶绳|难度|先锋", text):
        draft["sport"] = "难度"
    if "停车" in text or "车位" in text:
        draft["parking"] = not bool(re.search("不需要停车|不要停车", text))
    if wall := WALL.search(text):
        if negated(text, wall):
            draft["avoidOverhang"] = "仰角" in wall[0]
        else:
            draft["wall"] = wall[0]
    if when := re.search(
        r"(?:这|下)?(?:周|星期)[一二三四五六日天末](?:早上|下午|上午|晚上)?", text
    ):
        draft["availability"] = when[0]
    goals = focus_terms(text)
    if goals:
        draft["goal"] = (
            "、".join(g for g in goals if g not in ("大仰角", "仰角", "缓板"))[:60]
            or None
        )
    for _, value in prices(normalized(text)):
        draft["budget"] = value
    return draft


def route(text, m):
    if re.search("记住|帮我记下|保存.{0,5}偏好|记一下", text):
        return "profile"
    if re.search(
        "满意|不错|谢谢|喜欢这家|推荐得好|不喜欢这家|有帮助|没帮助|不合适", text
    ) and not DATE.search(text):
        return "feedback"
    multi = COUNT.search(text)
    if (
        (multi and (number(multi[1]) > 1 or multi[2]))
        or (EDIT.search(text) and m.task == "plan")
        or (
            len(DATE.findall(text)) >= 2
            and re.search("各练|各去|各爬|各一|分别练|每天练|每次练", text)
        )
        or re.search("训练计划|训练安排|安排.{0,5}训练|这周练|排个计划|训练日程", text)
        and not re.search("怎么|如何|原则", text)
    ):
        return "plan"
    business = bool(
        DATE.search(text)
        or re.search(
            r"找.{0,7}馆|推荐.{0,5}(?:馆|店|家)|哪.{0,4}馆|营业|查.{0,4}价格|杭州|停车|预算|票价|评价|优惠|对比|换线|场馆|哪家|次卡能用",
            text,
        )
    )
    business = business or bool(CARD.search(text))
    teaching = bool(TECH.search(text) or re.search("练习|怎么练|教我|如何练", text))
    if m.task == "plan" and not (
        re.search("单独找|只找|只推荐一家", text)
        or (teaching and not business and re.search("怎么|如何|为什么", text))
    ):
        return "plan"
    if (
        not business
        and not re.search("再查一次|重新查|重查|找馆|查馆", text)
        and (teaching or not m.task or m.task == "knowledge" and not m.plan.city)
    ):
        return "knowledge"
    continuation = (
        m.task == "knowledge"
        and m.topics
        and re.search(
            "这个|这些|这种|刚才|刚说|刚提|上面|刚讲|之前说|怎么去|去哪里练|能练", text
        )
    )
    return "joint" if teaching or m.task == "joint" or continuation else "search"


def days(word, now, next_week=False):
    if word[0].isdigit():
        return [datetime.strptime(word, "%Y-%m-%d").date()]
    if word[0] in "今明后":
        return [now.date() + timedelta(days="今明后".index(word[0]))]
    monday = now.date() - timedelta(days=now.weekday())
    if word.startswith("下") or next_week and not word.startswith(("这", "本")):
        monday += timedelta(days=7)
    offsets = (
        [5, 6]
        if word.endswith("末")
        else ["一二三四五六日".index(word[-1].replace("天", "日"))]
    )
    return [monday + timedelta(days=i) for i in offsets]


def windows(text, now, plan, old):
    markers = list(DATE.finditer(text))
    if not markers:
        return []
    result = []
    period = None
    for i in reversed(range(len(markers))):
        d = markers[i]
        seg = text[d.end() : markers[i + 1].start() if i + 1 < len(markers) else None]
        seg = COUNT.sub("", seg)
        clock = RANGE.search(seg) or SINGLE.search(seg) or re.search(PERIOD, d[0] + seg)
        if clock:
            period = _times(clock[0], None, None)
        start, end = period or (None, None)
        on = (
            start.hour * 60 + start.minute
            if start
            else old.start
            if old
            else plan.start
        )
        length = (
            end.hour * 60 + end.minute - on
            if end
            else old.minutes
            if old
            else plan.minutes
        )
        for day in days(d[0], now, "下周" in text or "下星期" in text):
            result.append(Slot(day=day, start=on, minutes=length))
    return sorted(result, key=lambda x: (x.day, x.start))


def update_schedule(text, m, now, p):
    # "再查一次" changes freshness, not the requested number of sessions.
    count = COUNT.search(
        re.sub(
            r"(?:查|核实|核对|看看|重试|查询|确认|再来|刷新|算|复查|检查|更新|再排|重排|重新排|重做|再做|再规划|重新规划)(?:一|1)次",
            "",
            text,
        )
    )
    order = EDIT.search(text)
    change = re.search("改到|改为|换成|换到|挪到|移到|改成|改至|调整到", text)
    if order and change:
        # Resolve references against the clause containing the edit, ignoring
        # earlier clauses that explicitly hold another session fixed.
        targets = list(EDIT.finditer(text[: change.start()]))
        if targets:
            order = targets[-1]
    dates = list(DATE.finditer(text))
    before = m.windows or [v.slot for v in m.previous_plan]
    if order and not before and not change:
        order = None
    if order and m.previous_plan:
        before = [v.slot for v in m.previous_plan]
    if (
        before
        and not dates
        and change
        and (
            clock := RANGE.search(text)
            or SINGLE.search(text)
            or re.search(PERIOD, text)
        )
    ):
        start, end = _times(clock[0], None, None)
        at = start.hour * 60 + start.minute
        if order and not 1 <= number(order[1]) <= len(before):
            raise Clarify("请确认要调整的是第几场。")
        m.windows = [
            Slot(
                day=s.day,
                start=at,
                minutes=end.hour * 60 + end.minute - at if end else s.minutes,
            )
            if not order or i == number(order[1])
            else s
            for i, s in enumerate(before, 1)
        ]
        order = None
    if (
        count
        and re.search("各练|各去|各爬|各一|分别练|每天练", text)
        and len(dates) > 1
    ):
        count = None
    if count:
        lo, hi = number(count[1]), number(count[2] or count[1])
        if not 1 <= lo <= hi <= 7:
            raise Clarify("一次可以安排 1 到 7 场，请确认次数。")
        m.minimum, m.maximum = lo, hi
    if (
        order
        and not dates
        and (focus_terms(text) or re.search("练|主题|内容|课程", text))
    ):
        order = None
    if order or (
        before and len(dates) >= 2 and change and dates[0].start() < change.start()
    ):
        slots = (
            [item.slot for item in m.previous_plan]
            if order and m.previous_plan
            else before.copy()
        )
        if order:
            idx = number(order[1]) - 1
        else:
            source = days(dates[0][0], now)
            idx = next((i for i, s in enumerate(slots) if s.day in source), -1)
        if idx < 0 or idx >= len(slots):
            raise Clarify("找不到要调整的那场，请确认原日期和目标时段。")
        new = windows(text[change.end() :] if change else text, now, p, slots[idx])
        if len(new) != 1:
            raise Clarify("请为这次训练指定一个日期和时段。")
        if any(s.day == new[0].day for i, s in enumerate(slots) if i != idx):
            raise Clarify("同一天已有安排，请换一个日期。")
        slots[idx] = new[0]
        m.windows = sorted(slots, key=lambda s: (s.day, s.start))
    elif dates and (
        not before
        or len(dates) > 1
        or re.search("新增|再加|增加|都改|还可以|开放时间|也有空", text)
    ):
        new = windows(text, now, p, None)
        proposed = (
            before + new if re.search("新增一天|再加|增加周|也有空", text) else new
        )
        if len(proposed) > 7 or len({s.day for s in proposed}) != len(proposed):
            raise Clarify("请提供最多七个不同日期，每天选择一个训练时段。")
        m.windows = sorted(proposed, key=lambda s: (s.day, s.start))
    if not count and not before and len(m.windows) > 1 and m.minimum == m.maximum == 1:
        m.minimum = m.maximum = len(m.windows)
    if len(m.windows) > 7 or len({s.day for s in m.windows}) != len(m.windows):
        raise Clarify("请提供最多七个不同日期，每天选择一个训练时段。")
    if CLEAR_BUDGET.search(text):
        m.total = None
    for clause in re.split("[，。；,;]", text):
        if re.search("单次票|每次|单场", clause):
            continue
        for _, amount in prices(COUNT.sub("", clause)):
            m.total = amount


# Incremental spend and posted ticket price are independent. A covered
# visit may cost zero even when its venue posts a much more expensive ticket.
EXTRA = re.compile(
    r"(?:新增|额外|另付|再付|自付|自费|补差|补交|补钱|掏钱|另花|再花|(?:实在不行|否则|用不了|不能用|没卡|没有卡|刷不了)(?:再买|就买|买)?单次票)"
    r"(?:花费|开销|费用|支出|预算|总额|金额|最多|不超过|上限|是|为|调到|改为|改到|在|花|付|只|再|也)*"
    r"(?P<amount>\d+(?:\.\d+)?)(?![\d.])(?:元|块|以内)?(?!次|场|小时|分钟|公里|点)"
)


def incremental_limit(text, m):
    if CLEAR_BUDGET.search(text) or re.search(
        "取消(?:自费|自付|额外|补差)(?:限制|上限)", text
    ):
        m.extra_limit = None
    values = {
        int(float(hit["amount"])) if len(hit["amount"]) < 12 else 1000001
        for hit in EXTRA.finditer(text)
    }
    if len(values) > 1 or any(v > 1000000 for v in values):
        raise Clarify("请提供一个明确的本次新增费用上限。")
    if values:
        m.extra_limit = values.pop()
    return EXTRA.sub("", text)


def bind(turn, task, now):
    """Merge explicit edits first. Apply optional preferences to a fresh projection only."""
    m = turn.memory
    text = normalized(turn.message.replace(" ", ""))

    text = re.sub(r"不(?:能|要|得)?(?:高于|大于|超过|超)(?=\d)", "不超过", text)
    text = re.sub(
        r"((?:票价|价格|预算)?(?:上限|票价|价格|预算))(?:压|降|减|升|加|涨|调|调整|收紧|放宽)(?:低|高)?(?:为|成|至|到)(?=\d)",
        r"\1改到",
        text,
    )
    # Normalize a *requested quote* separately from a new price cap. Explicit
    # amounts are still parsed, and an incomplete budget still prompts for one.
    if re.search(
        "比较|对比|最便宜|便宜的|核对|重查|看看|多少钱|查一下|票价如何|报价", text
    ):
        text = re.sub(
            r"(?:单次)?(?:票价|价格)(?!改|上限|为|限制|不超|最多|\d)", "报价", text
        )
    text = re.sub(
        r"不要(?=停车|车位|淋浴|洗澡|租鞋|租岩鞋|咖啡|储物柜|空调|更衣室|饮水机|餐饮)",
        "不需要",
        text,
    )
    text = text.replace("租到鞋", "租鞋")
    text = re.sub(r"(?:没在|不在|没有在|避开|不要)(?:进行)?换线", "正常开放", text)
    if (
        m.plan.day
        and re.search("原先|原来|之前|刚才|刚刚", text)
        and re.search("现在(?:行吗|能去吗|可以吗|怎么样)", text)
    ):
        raise Clarify("是核对原先的到访时间，还是现在就去？请再确认日期和时段。")
    if task == "plan":
        # The single-visit parser may consume a session count as money or a time range.
        clauses = [c for c in re.split("[，。；,;]", text)]
        scrub = []
        for c in clauses:
            if not re.search("单次票|每次|单场", c):
                c = re.sub(
                    r"(?:额外|新增|总|预算|不超过|最多|改为|改到|价钱|限制|在|为|不高于)*\d+(?:[.]\d+)?(?:元|块|以内)",
                    "",
                    c,
                )
                c = re.sub(
                    r"(?:总?预算|上限|不超过|最多)(?:限制|改到)?\d*(?:[.]\d+)?", "", c
                )
            scrub.append(COUNT.sub("", DATE.sub("", c)))
        simple = "，".join(scrub)
        simple = re.sub(PERIOD, "", RANGE.sub("", SINGLE.sub("", simple)))
    else:
        simple = incremental_limit(text, m)
    # Preserve city on terse follow-ups. Do not interpret a bare imperative as a new city.
    # Keep card edits separate from time, budget and facility parsing.
    p = extract(turn.history, CARD.sub("次卡", simple), now, m)
    if edit := re.search(
        r"(?:改到|换到|改去|城市改为)([一-鿿]{2,5}?)(?:市)?(?=明天|后天|今天|，|。|$)",
        text,
    ):
        if (
            CARD.search(edit[1])
            or DATE.search(edit[1])
            or re.search(
                "周|时间|星期|下午|上午|晚上|预算|今天|明天|后天|今早|明早|傍晚|点",
                edit[1],
            )
        ):
            p.city = m.plan.city or p.city
        else:
            p.city = edit[1]
    elif "杭州" in text:
        p.city = "杭州"
    elif m.plan.city and not re.search("我在|人在|改到|换到|城市|^在", text):
        p.city = m.plan.city
    elif (
        not m.plan.city
        and p.city
        and re.search(
            "练|帮|要|喜欢|稳定|晚上|空|时间|周|日程|训练|想|安排|我的|有空|这次|再查|改成|听说|一家|一次|重查|帮忙",
            p.city,
        )
    ):
        p.city = None
    if (dates := DATE.findall(text)) and task != "plan" and not p.day:
        p.day = days(dates[-1], now)[0]
    if task == "plan":
        update_schedule(text, m, now, p)
        p.day = None
        p.reference = None
    if not m.turns and p.card:
        m.pay = "required"
    update_payment(m, text)
    p.card = False
    if CLEAR_BUDGET.search(text):
        # A replacement bound after cancellation applies within the same turn.
        tail = text[list(CLEAR_BUDGET.finditer(text))[-1].end() :]
        if (
            not list(prices(tail))
            or task == "plan"
            and not re.search("单次票|单场|每次", tail)
        ):
            p.budget = p.prefer_budget = None
        if "budget" not in m.ignore:
            m.ignore.append("budget")
    if "停车" in text and "parking" not in m.ignore:
        m.ignore.append("parking")
    if re.search("墙型不限|不限制墙型|取消墙型|不要限制墙型", text):
        m.wall_type = None
        p.avoid_overhang = False
    if re.search("换成抱石|只要抱石|改成抱石|不限类型", text) and m.wall_type in (
        "顶绳",
        "先锋",
    ):
        m.wall_type = None
    if overhang := re.search("大?仰角", text):
        if "wall" not in m.ignore:
            m.ignore.append("wall")
        p.avoid_overhang = negated(text, overhang)
        m.wall_type = (
            None if p.avoid_overhang else ("大仰角" if "大仰角" in text else "仰角")
        )
    if (
        re.search("只要|必须|专门练|一定要|练顶绳|练先锋", text)
        and (wall := WALL.search(text))
        and not negated(text, wall)
    ):
        m.wall_type = wall[0]
        if not re.search("免费|安静|人少|不排队|地铁|轮椅", text):
            p.unsupported = False
    if re.search("类型不限|不限类型|都能爬", text) and "sport" not in m.ignore:
        m.ignore.append("sport")
    if (
        re.search("口碑|评价|反馈|怎么看|怎么说|印象|口耳相传|岩友.{0,6}感受", text)
        and not re.search("不看|不用|取消", text)
        and "reviews" not in p.preferences
    ):
        p.preferences.append("reviews")
    m.plan = p
    m.task = task
    p = p.model_copy(deep=True)
    pref = turn.profile
    if pref.enabled:
        if not p.city:
            p.city = pref.city
        if "sport" not in m.ignore:
            if not p.sport:
                p.sport = pref.sport
            if not p.grade and (not p.sport or p.sport == pref.sport):
                p.grade = pref.grade
        if (
            pref.parking
            and "parking" not in m.ignore
            and "停车场" not in p.facilities + p.prefer_facilities
        ):
            p.prefer_facilities.append("停车场")
        if "budget" not in m.ignore and p.budget is None and p.prefer_budget is None:
            p.prefer_budget = pref.budget
        if task == "plan" and not m.windows and pref.availability:
            saved = windows(pref.availability, now, p, None)
        else:
            saved = []
    else:
        saved = []
    slots = (
        (m.windows or saved)
        if task == "plan"
        else [Slot(day=p.day, start=p.start, minutes=p.minutes)]
        if p.day
        else []
    )
    return p, slots


def question(p, slots, m, now):
    if not p.city:
        return "你想在哪座城市训练？可以直接回复城市名，例如「杭州」。"
    if not slots or (m.task == "plan" and len(slots) < m.minimum):
        return (
            "还需要哪些日期和时段可以训练？请给出足够的可用时间，例如周三、周五晚上。"
        )
    for s in slots:
        if issue := clarification(s.bind(p), now):
            return issue
    return ""
