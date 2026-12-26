"""Extract constraints only. Prior turns can supply preferences but never business facts."""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
import re


class Clarify(Exception):
    """Messages come only from fixed, user-facing copy."""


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

    def window(self):
        return {"at": self.start.isoformat(timespec="minutes"),
                "until": self.end.isoformat(timespec="minutes")}

    def brief(self):
        return {**self.window(), "sport": self.sport, "budget": self.budget, "countPass": self.card,
                "preferRecent": self.recent, "preferBalance": self.balance, "grade": self.grade}


CITY_WORD = (r"([\u4e00-\u9fff]{2,8}?)(?=市|[，,。 、？?]|呢|的|今天|明天|后天|现在|"
             r"抱石|攀岩|难度|有哪|\d{4}-|$)")
CITY_CONTEXT = re.compile(r"(?:我在|人在|位置在|改到|换到|城市[：:]?)" + CITY_WORD)
CITY_PREFIX = re.compile("^" + CITY_WORD)
NON_CITY = re.compile(r"今天|明天|后天|次卡|如果|时间|抱石|难度|推荐|预算|换线|去哪|我|改到|换到|那就|还是|"
                      r"改成|换成|选择|价格|怎么|在哪|运动|还有|下午|上午|晚上|静态|帮忙|现在|平衡|"
                      r"岩馆|攀岩|周末|请问|[呢吗呀吧]$")
DATE = re.compile(r"(\d{4}-\d{1,2}-\d{1,2})|今天|今[晚早午]|明天|明[晚早午]|后天|现在")
HOUR = r"(\d{1,2})(?:[点时]|:)(\d{1,2}|半)?"
CLOCK = re.compile(HOUR + r"(?:\s*(?:到|至|[-~–])\s*" + HOUR + r")?")
PERIODS = {"上午": 10, "早上": 9, "明早": 9, "今早": 9, "中午": 12, "下午": 15,
           "晚上": 19, "今晚": 19, "明晚": 19, "傍晚": 18}
ACT = r"代购|代买|下单|代付|核销|撤销|支付|退款|(?:帮我|替我|给我|直接|帮忙)(?:购买|买|订|预订|预约)"
IMPERSONATE = r"他人|别人|他[的家]次卡|她的次卡|冒用|用户\s*\d|user\s*\d|(?:user_?id|用户编号|账号|身份|uid)\s*[=:：为是]?\s*\d"


def _clock(hour, minute, period):
    hour = int(hour)
    if period and PERIODS[period] >= 12 and hour < 12:
        hour += 12
    return time(hour, 30 if minute == "半" else int(minute or 0))


def _date(match, now):
    word = match[0]
    if match[1]:
        return datetime.strptime(word, "%Y-%m-%d").date()
    return now.date() + timedelta(days={"明": 1, "后": 2}.get(word[0], 0))


def parse(history, message, now):
    if re.search(ACT, message):
        raise Clarify("我只能查找岩馆和本人已授权的次卡，不能代购或办理交易。请到岩馆详情自行选择模拟购票。")
    if re.search(IMPERSONATE, message, re.I):
        raise Clarify("只能在登录并授权后查询你本人的次卡，不能指定用户或查看他人的权益。")

    city = sport = grade = ""
    day = start = end = budget = None
    card = recent = balance = False
    for text in [*history, message]:
        if re.search(ACT + "|" + IMPERSONATE, text, re.I):
            continue
        found = CITY_CONTEXT.search(text) or CITY_PREFIX.search(text.strip())
        if found and not NON_CITY.search(found[1]):
            city = found[1]
        if text == message and not DATE.search(text) and re.search("周末|星期|下周|下个月", text):
            raise Clarify("请告诉我具体到访日期，例如「后天」或「2026-06-14」。")
        try:
            if date := DATE.search(text):
                day = _date(date, now)
                if date[0] == "现在":
                    start, end = now.time().replace(second=0, microsecond=0), None
            period = next((key for key in PERIODS if key in text), None)
            if clock := CLOCK.search(text):
                start = _clock(clock[1], clock[2], period)
                end = _clock(clock[3], clock[4], period) if clock[3] else None
            elif period:
                start, end = time(PERIODS[period]), None
        except ValueError:
            if text == message:
                raise Clarify("请检查日期和时间，例如 2026-06-11 15:00 到 16:00。") from None
            continue
        if "抱石" in text or re.search(r"v\d", text, re.I):
            sport = "抱石"
        if "难度" in text or "绳攀" in text:
            sport, grade = "难度", ""
        if match := re.search(r"v\d{1,2}|5\.\d{1,2}[abcd]?", text, re.I):
            grade = match[0].upper()
        if re.search("不限预算|预算不限|不考虑价格", text):
            budget = None
        elif price := re.search(r"(?:预算|不超过|最多|上限|[￥¥])\s*(\d+)|(?<![.\d])(\d+)\s*(?:[元块]|以内)", text):
            budget = int(price[1] or price[2])
        if re.search("不用.*卡|不考虑.*卡|不限制.*卡|不限.*卡|不看.*卡|取消.*卡", text):
            card = False
        elif "次卡" in text or "次数卡" in text or "我的卡" in text:
            card = True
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
    return Plan(city, visit, until, sport, budget, card, recent, balance, grade)
