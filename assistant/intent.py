"""Keep preferences from recent user turns. Never carry over business facts or consent."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
import re


class Clarify(Exception):
    """User-facing copy only. Never interpolate raw messages."""


@dataclass(frozen=True)
class Plan:
    city: str
    start: datetime
    end: datetime
    sport: str
    budget: int | None
    card: bool
    recent: bool
    balance: bool
    grade: str
    feedback: bool

    def window(self):
        return {"at": self.start.isoformat(timespec="minutes"),
                "until": self.end.isoformat(timespec="minutes")}

    def brief(self):
        return {**self.window(), "sport": self.sport, "budget": self.budget, "countPass": self.card,
                "preferRecent": self.recent, "preferBalance": self.balance, "grade": self.grade,
                "feedback": self.feedback}


CITY_WORD = (r"([\u4e00-\u9fff]{2,8}?)(?=市|[，,。 、？?]|呢|的|今天|明天|后天|现在|"
             r"抱石|攀岩|难度|有哪|附近|\d{4}-|$)")
CITY_CONTEXT = re.compile(r"(?:我在|现在在|目前在|人在|位置在|改到|换到|想去|明天去|城市[：:]?)" + CITY_WORD)
CITY_PREFIX = re.compile("^" + CITY_WORD)
NON_CITY = re.compile(r"今天|明天|后天|次卡|如果|时间|抱石|难度|推荐|预算|换线|去哪|我|改到|换到|那就|还是|"
                      r"改成|换成|选择|价格|怎么|在哪|运动|还有|下午|上午|晚上|静态|现在|平衡|反馈|"
                      r"岩馆|攀岩|周末|请问|评价|[呢吗呀吧]$")
DATE = re.compile(r"(\d{4}-\d{1,2}-\d{1,2})|今天|今[晚早午]|明天|明[晚早午]|后天|现在")
PERIODS = {"上午": 10, "早上": 9, "明早": 9, "今早": 9, "中午": 12, "下午": 15,
           "晚上": 19, "今晚": 19, "明晚": 19, "傍晚": 18, "凌晨": 2}
PERIOD = "|".join(PERIODS)
HOUR = rf"({PERIOD})?\s*(\d{{1,2}})\s*"
MINUTE = r"([:：]\d{1,2}|(?:点|时(?!间))(?:\d{1,2}分?|半|整)?)"
RANGE = re.compile(r"(?<![.\dVv])" + HOUR + MINUTE + r"?\s*(?:到|至|[-~–—])\s*" +
                   HOUR + MINUTE + r"?(?!\d)")
SINGLE = re.compile(r"(?<![.\dVv])" + HOUR + MINUTE)
ACT = re.compile(r"代购|代买|下单|代付|核销|撤销|支付|退款|(?:帮我|替我|给我|直接|帮忙).*?(?:购买|买|订|购票|预约)")
IMPERSONATE = re.compile(r"他人|别人|他[的家]次卡|她的次卡|冒用|用户\s*\d|user\s*\d|"
                         r"(?:user_?id|用户编号|账号|身份|uid)\s*[=:：为是]?\s*\d", re.I)


def _date(match, now):
    word = match[0]
    if match[1]:
        return datetime.strptime(word, "%Y-%m-%d").date()
    return now.date() + timedelta(days={"明": 1, "后": 2}.get(word[0], 0))


def _number(match):
    total = digit = 0
    for ch in match[0].replace("两", "二"):
        if ch in "十百千":
            total += (digit or 1) * {"十": 10, "百": 100, "千": 1000}[ch]
            digit = 0
        else:
            digit = "零一二三四五六七八九".index(ch)
    return str(total + digit)


def _clock(period, hour, suffix):
    hour = int(hour)
    if period and PERIODS[period] >= 12 and hour < 12:
        hour += 12
    minute = (suffix or "")[1:].rstrip("分整")
    return time(hour, 30 if minute == "半" else int(minute or 0))


def _times(text, start, end):
    # Parse both endpoints independently: the period of the second must not affect the first.
    text = re.sub(r"\d{4}-\d{1,2}-\d{1,2}", "", text)
    if span := RANGE.search(text):
        if text[span.end():].strip().startswith(("元", "块")):
            raise Clarify("请只给一个预算上限，例如「不超过 100 元」。")
        start = _clock(span[1], span[2], span[3])
        end = _clock(span[4] or span[1], span[5], span[6])
    elif clock := SINGLE.search(text):
        if len(SINGLE.findall(text)) != 1 or re.search(r"到|至|[-~–]", text[clock.end():].strip()[:1]):
            raise Clarify("请明确一段起止时间，例如「下午 3 点到 5 点」。")
        start, end = _clock(*clock.groups()), None
    elif period := re.search(PERIOD, text):
        start, end = time(PERIODS[period[0]]), None
    if length := re.search(r"(\d{1,2})\s*小时", text):
        start = start or time(15)
        if not 0 < int(length[1]) < 24 - start.hour:
            raise Clarify("请给出同一天内的练习时段。")
        end = time(start.hour + int(length[1]), start.minute)
    return start, end


def _price(text, previous):
    if re.search("不限预算|预算不限|不考虑价格", text):
        return None
    if re.search(r"预算\s*\d+\s*[-~至到]\s*\d+", text):
        raise Clarify("请只给一个预算上限，例如「不超过 100 元」。")
    if limit := re.search(r"(?:低于|少于|小于|不到|<(?![=]))\s*(\d+)", text):
        return max(0, int(limit[1]) - 1)  # The catalog uses whole yuan.
    if price := re.search(r"(?:预算|不超过|最多|上限|不高于|<=|[≤￥¥])\s*(\d+)|"
                          r"(?<![.\dVv])(\d+)\s*(?:[元块]|以内)", text):
        return int(price[1] or price[2])
    if "预算" in text:
        raise Clarify("这次的单次票预算上限是多少元？")
    return previous


def parse(history, message, now):
    if ACT.search(message):
        raise Clarify("我只能查找岩馆和本人已授权的次卡，不能代购或办理交易。请到岩馆详情自行选择模拟购票。")
    if IMPERSONATE.search(message):
        raise Clarify("只能在登录并授权后查询你本人的次卡，不能指定用户或查看他人的权益。")

    city = sport = grade = ""
    day = start = end = budget = None
    card = recent = balance = feedback = False
    for i, text in enumerate([*history, message]):
        if ACT.search(text) or IMPERSONATE.search(text):
            continue
        current = i == len(history)
        found = CITY_CONTEXT.search(text) or CITY_PREFIX.search(text.strip())
        if found and not NON_CITY.search(found[1]):
            city = found[1]
        if current and not DATE.search(text) and re.search("周末|星期|下周|下个月", text):
            raise Clarify("请告诉我具体到访日期，例如「后天」或「2026-06-14」。")
        text = re.sub(r"[零一二三四五六七八九两十百千]+(?=点|时(?!间)|元|块|到|至|小时)", _number, text)
        try:
            if date := DATE.search(text.replace("现在", "")) or DATE.search(text):
                day = _date(date, now)
                if date[0] == "现在":
                    start, end = now.time().replace(second=0, microsecond=0), None
            budget = _price(text, budget)
            start, end = _times(text, start, end)
        except Clarify:
            if current:
                raise
            continue
        except ValueError:
            if current:
                raise Clarify("请检查日期和时间，例如 2026-06-11 15:00 到 16:00。") from None
            continue
        if "抱石" in text or re.search(r"v\d", text, re.I):
            sport = "抱石"
        if "难度" in text or "绳攀" in text:
            sport, grade = "难度", ""
        if match := re.search(r"v\d{1,2}|5\.\d{1,2}[abcd]?", text, re.I):
            grade = match[0].upper()
        if re.search("不用.*卡|不考虑.*卡|不限制.*卡|不限.*卡|不看.*卡|取消.*卡", text):
            card = False
        elif "次卡" in text or "次数卡" in text or "我的卡" in text:
            card = True
        if re.search("评价|反馈|口碑|岩友怎么说", text):
            feedback = not re.search("不在意|不考虑|不看", text)
        if "换线" in text or "换过线" in text or "新线" in text:
            recent = not re.search("不在意|不考虑|不看", text)
        if "平衡" in text or "静态" in text:
            balance = not re.search("不练|不需要", text)
    if not city:
        raise Clarify("你想在哪座城市攀岩？可以说「杭州，明天下午」。")
    if day is None:
        raise Clarify("打算哪天去？我需要按到访时间核对营业和换线安排。")
    visit = datetime.combine(day, start or time(15))
    until = datetime.combine(day, end) if end else visit + timedelta(hours=1)
    if until <= visit or visit < now.replace(second=0, microsecond=0):
        raise Clarify("请选择未来的同一天时段，结束时间要晚于开始时间。")
    return Plan(city, visit, until, sport, budget, card, recent, balance, grade, feedback)
