"""Recognize quantities by unit before merging them into a search plan.

Mask dates, clocks, duration, climbing grades and radii so a number cannot also
become a price. A follow-up without a quantity retains the existing value.
"""
import re
from decimal import Decimal, ROUND_CEILING

from assistant.intent import DATE, RANGE, SINGLE, Clarify, _date, _number, _times

CHINESE_NUM = r"[零〇一二三四五六七八九两十百千]+"
DIGITS = str.maketrans("零〇一二三四五六七八九两", "001234567892")
DURATION = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?|半)\s*(小时|分钟)")
DISTANCE = re.compile(r"(\d+(?:\.\d+)?)\s*(公里|千米|km|米)", re.I)
GRADE = re.compile(r"(?<![\d.])(?:v\d{1,2}|5\.\d{1,2}[abcd]?)(?!\d|\s*(?:元|块|公里|km|米|小时))", re.I)
PRICE_TERM = r"价格|价钱|票价|预算|最多|至多|上限|不超过|不高于|低于|不到|少于|小于|[￥¥<≤]"
PRICE = re.compile(
    rf"(?P<prefix>(?:{PRICE_TERM})[为在是还改放宽提到高降低至仅限￥¥≤=<不超过最多价钱：: ]*)"
    r"(?P<amount>\d+(?:\.\d+)?)|"
    r"(?<![Vv\d.])(?P<unit>\d+(?:\.\d+)?)\s*(?:元|块|以内)"
)
CORRECTION = r"改[成到为]|换[成到]|更正|纠正|说错|不是.+是"
PRICE_QUESTION = "请只给一个预算上限，例如「不超过 100 元」。"


def _quantity(match):
    value = match[0].replace("〇", "零")
    if not re.search("[十百千]", value):
        return str(int(value.translate(DIGITS)))
    return _number(re.match(CHINESE_NUM, value))


def normalized(text):
    text = text.replace("个小时", "小时").replace("钟头", "小时").replace("个钟", "小时")
    # Normalize local price edits before an unmarked Chinese amount loses its unit.
    text = re.sub(
        rf"(预算|票价|价格)\s*(?:{CHINESE_NUM}|\d+(?:\.\d+)?)\s*(?:元|块)?改[到成为](?=(?:{CHINESE_NUM}|\d+)(?:元|块|[，,。]|$))",
        r"\1改到", text,
    )
    text = re.sub(r"(?<=\d)千米", "公里", text)
    text = re.sub(CHINESE_NUM + r"(?=点|时(?!间)|公里|千米|米|元|块|到|至|小时|分钟|以内|以下)", _quantity, text)
    # Also normalize currency without an explicit unit, including “预算还是一百”。
    return re.sub(
        rf"((?:{PRICE_TERM})[为在是还改放宽提到高降低至不超过最多价钱：: ]*)({CHINESE_NUM})",
        lambda m: m[1] + _quantity(re.match(CHINESE_NUM, m[2])), text,
    )


def schedule(plan, text, now):
    dates = list(DATE.finditer(text.replace("现在", ""))) or list(DATE.finditer(text))
    if dates:
        if len({d[0] for d in dates}) > 1 and not re.search(CORRECTION, text):
            raise Clarify("这次打算哪一天去？请先选一个日期。")
        d = dates[-1]
        plan.day = _date(d, now)
        if d[0] == "现在":
            plan.start = now.hour * 60 + now.minute
    elif re.search("周末|星期|下周|礼拜|周[一二三四五六日天]|下个月|过几天", text):
        plan.day = None

    # Bare “3-5” may be a clock range. A following unit makes this a different question.
    if re.search(r"\d+\s*[-到至~或]\s*\d+\s*(?:km|公里|千米|米|分钟|小时)", text, re.I):
        raise Clarify("请给一个明确的距离或练习时长。")
    lengths = list(DURATION.finditer(text))
    if len(lengths) > 1:
        raise Clarify("请告诉我这次打算练习多少分钟。")
    clock = DURATION.sub(" ", text)
    start, end = _times(clock, None, None)
    if start:
        plan.start = start.hour * 60 + start.minute
    if end:
        plan.minutes = end.hour * 60 + end.minute - plan.start
    if lengths:
        found = lengths[0]
        duration = Decimal("0.5" if found[1] == "半" else found[1]) * (60 if found[2] == "小时" else 1)
        if not 0 < duration < 1440 or int(duration) != duration or end and duration != plan.minutes:
            raise Clarify("请核对起止时间和练习时长，给出同一天内的一段时间。")
        plan.minutes = int(duration)
    if re.search("不限时间|时间不限", text):
        plan.start, plan.minutes = 900, 60


def money_text(phrase):
    for kind in (DATE, DURATION, DISTANCE, GRADE):
        phrase = kind.sub(" ", phrase)
    if re.search(r"\d+\s*(?:元|块)?\s*[-到至~或]\s*\d+\s*(?:元|块)", phrase):
        raise Clarify(PRICE_QUESTION)
    if re.search(r"(?:预算|价格|票价)\s*[-−]\s*\d+", phrase):
        raise Clarify(PRICE_QUESTION)
    return SINGLE.sub(" ", RANGE.sub(" ", phrase))


def prices(phrase):
    masked = money_text(phrase)
    if re.search(r"(?:至少|不低于|不小于|高于|大于)\s*\d+|\d+\s*(?:元|块)(?:以上|起)", masked):
        raise Clarify("当前按单次票上限筛选，请确认最多能接受多少元。")
    for amount in PRICE.finditer(masked):
        value = Decimal(amount["amount"] or amount["unit"])
        strict = re.search(r"低于|少于|小于|不到|<(?![=])", amount["prefix"] or "")
        # The catalog is integer yuan. Strictly below 88.5 and ≤88 both allow 88.
        ceiling = int(value.to_integral_value(rounding=ROUND_CEILING)) - 1 if strict else int(value)
        if ceiling < 0:
            raise Clarify(PRICE_QUESTION)
        yield masked[:amount.start()], ceiling
