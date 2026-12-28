"""The only model-visible tools. All business checks and effective values come from Java."""

import re
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, StrictInt, TypeAdapter, ValidationError

from .io import together
from .schema import Candidate, Fault, Identifier, Memory, NoArgs, Plan, Sport


# Never project free text, account IDs, scopes, instructions or credentials to a provider.
class Wall(BaseModel):
    id: Identifier
    name: str
    sport: Sport
    status: Literal["OPEN", "RESET", "CLOSED", "UNKNOWN"]
    style: str
    lastReset: datetime | None


CANDIDATE_LIMIT = 25
HOURS = r"(?:[01]\d|2[0-3]):[0-5]\d[–-](?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)"


class Venue(BaseModel):
    id: Identifier
    name: str
    city: str
    status: Literal["OPEN", "CLOSED", "UNKNOWN"]
    distanceKm: float = Field(ge=0, allow_inf_nan=False)
    minPrice: StrictInt | None = Field(ge=0, le=1000000)
    facilities: list[str]
    walls: list[Wall]
    hours: list[str] = Field(default_factory=list, max_length=17)  # 16 daily rules plus one merged spill from yesterday


class Pass(BaseModel):
    shopIds: list[Identifier]
    remaining: StrictInt = Field(gt=0, le=1000)
    expiresAt: datetime


class PublicOffer(BaseModel):
    shopId: Identifier
    price: StrictInt = Field(ge=0, le=1000000)
    remaining: StrictInt | None = Field(ge=0)


class Product(PublicOffer):
    type: Literal["COUNT", "SINGLE", "TIME"]


class Campaign(PublicOffer):
    status: Literal["UPCOMING", "LIVE", "SOLD_OUT", "ENDED", "DISABLED"]
    remaining: StrictInt = Field(ge=0)


TOOLS = {
    "find_gyms": (
        NoArgs,
        "搜索已确认城市和时段的公开馆，返回营业、距离、开放墙区、换线、设施及票价综合筛选的候选。",
    ),
    "my_passes": (
        NoArgs,
        "用本轮受信授权取本人到访时有效次卡与候选店的交集。不可指定身份。可与搜索并行。",
    ),
    "confirm_gym": (
        Candidate,
        "按候选编号复核公开状态、营业、票价、目标墙等。推荐前必须核对拟选中的一家。",
    ),
    "peer_samples": (
        Candidate,
        "按候选编号查看对应运动类型和用户水平的有效评价数量、静态平衡标签数量。",
    ),
    "calendar": (Candidate, "查候选到访日营业日历、特殊日期、临时闭馆和对应墙区当天换线排期。"),
    "market": (Candidate, "核对候选店可售票卡、活动状态、进行中活动最低价格；不包含个人抢购资格。"),
}
SUPPLEMENTS = {"reviews": "peer_samples", "calendar": "calendar", "offers": "market"}


# Compile only static schemas at process start. Tool visibility, evidence and grants stay per turn.
_DEFINITIONS = {
    name: {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "strict": True,
            "parameters": {"required": [], **arguments.model_json_schema()},
        },
    }
    for name, (arguments, description) in TOOLS.items()
}
_VENUES = TypeAdapter(list[Venue])
_PASSES = TypeAdapter(list[Pass])
_PRODUCTS = TypeAdapter(list[Product])
_CAMPAIGNS = TypeAdapter(list[Campaign])


def definitions(names):
    # Isolate a mutable provider request, and keep the original registry order.
    return deepcopy([schema for name, schema in _DEFINITIONS.items() if name in names])


def matches_balance(wall):
    return any(label in wall.style for label in ("平衡", "缓板", "静态"))


class Evidence:
    """Fresh per turn. A thread remembers candidate IDs as references, never their availability."""

    def __init__(self, java, plan: Plan, now, memory: Memory):
        self.java, self.plan, self.now, self.memory = java, plan, now, memory
        self.venues = self.passes = None
        self.ranked, self.seen = [], set()
        self.confirmed = set()
        self.excluded = Counter()
        self.samples, self.market, self.calendar = {}, {}, {}
        self.truncated = False
        self.selected = None

    @property
    def required(self):
        return {tool for pref, tool in SUPPLEMENTS.items() if pref in self.plan.preferences}

    @property
    def searched(self):
        return self.venues is not None and (not self.plan.card or self.passes is not None)

    def available(self, strategy):
        allowed = set(TOOLS)
        if not self.plan.card:
            allowed.discard("my_passes")
        if strategy == "full":
            return allowed
        if not self.searched:
            return ({"find_gyms"} if self.venues is None else set()) | (
                {"my_passes"} if self.plan.card and self.passes is None else set()
            )
        # Dynamic discovery depends on both the current stage and extracted interests.
        return {"confirm_gym"} | self.required

    def pair(self, shop):
        return next((p for p in self.ranked if p[0].id == shop), None)

    def validate(self, name, args, exposed):
        if name not in exposed and (name, None) in self.seen and args == {}:
            raise Fault("duplicate")
        if name not in exposed:
            raise Fault("denied")
        try:
            arguments = TOOLS[name][0].model_validate(args, strict=True)
        except ValidationError:
            raise Fault("bad_arguments") from None
        shop = getattr(arguments, "id", None)
        if shop is not None and (not self.searched or not self.pair(shop)):
            raise Fault("bad_arguments")
        if (name, shop) in self.seen:
            raise Fault("duplicate")
        self.seen.add((name, shop))
        return shop

    rank_limit = 8
    candidate_limit = CANDIDATE_LIMIT
    projection = "summary"

    async def read_page(self, page, page_size=25):
        params = dict(city=self.plan.city, page=page, size=page_size, compact=True, **self.plan.window())
        if self.plan.km is not None:
            params["km"] = self.plan.km
        # Per-page metadata belongs to this day. A turn can query several dates concurrently.
        meta = {}
        raw = await self.java.get("public/shops", _page_info=meta, **params)
        rows = self.validate_page(raw, page_size)
        self.more = meta.get("more")
        if self.more and len(rows) < page_size:
            raise Fault("conflict")
        return rows

    def validate_page(self, raw, page_size):
        rows = _VENUES.validate_python(raw)
        if len(rows) > page_size or len({s.id for s in rows}) != len(rows):
            raise Fault("conflict")
        city = self.plan.city
        if city and len(city) > 2:
            city = city.removesuffix("市")
        for row in rows:
            if (
                not city or row.city not in (city, city + "市")
                or not all(re.fullmatch(HOURS, h) for h in row.hours)
                or len({w.id for w in row.walls}) != len(row.walls)
                or any(w.lastReset and w.lastReset > self.now for w in row.walls)
            ):
                raise Fault("conflict")
        return rows

    async def fetch(self, name, shop):
        window = self.plan.window()
        if name == "find_gyms":
            params = dict(city=self.plan.city, page=1, size=CANDIDATE_LIMIT + 1, **window)
            if self.plan.km is not None:
                params["km"] = self.plan.km
            return self.validate_page(await self.java.get("public/shops", **params), params["size"])
        if name == "my_passes":
            rows = await self.java.get("guide/cards", at=window["at"])
            valid = {}
            for card in _PASSES.validate_python(rows):
                if card.expiresAt <= datetime.fromisoformat(window["at"]):
                    raise Fault("conflict")
                for supported in card.shopIds:
                    valid.setdefault(supported, card)
            return valid
        candidate, wall = self.pair(shop)
        if name == "confirm_gym":
            current = Venue.model_validate(
                await self.java.get(f"public/shops/{shop}", **{self.projection: True}, **window)
            )
            if current != candidate:
                raise Fault("conflict")
            return {"confirmed": shop}
        if name == "peer_samples":
            rows = await self.java.get(f"shops/{shop}/reviews")
            kind = "BOULDER" if wall.sport == "抱石" else "ROPE"
            n = tags = 0
            for group in rows["groups"]:
                if group["discipline"] == kind and (
                    not self.plan.grade or self.plan.grade == group["level"]
                ):
                    tag = group["tags"].get("静态平衡", 0)
                    if (
                        type(group["samples"]) is not int
                        or type(tag) is not int
                        or not 0 <= tag <= group["samples"]
                    ):
                        raise Fault("conflict")
                    n += group["samples"]
                    tags += tag
            return {"samples": n, "balance": tags}
        if name == "calendar":
            rows = await self.java.get(f"public/shops/{shop}/calendar", month=str(self.plan.day)[:7])
            day = next((d for d in rows if d["date"] == str(self.plan.day)), None)
            if not day or day["status"] != "OPEN":
                raise Fault("conflict")
            if (
                type(day["special"]) is not bool
                or not isinstance(day["hours"], list)
                or len(day["hours"]) > 17
                or not all(
                    re.fullmatch(HOURS, h)
                    for h in day["hours"]
                )
            ):
                raise Fault("bad_data")
            pending = []
            for event in day["events"]:
                if event["wallId"] not in (None, wall.id):
                    continue
                start, end = datetime.fromisoformat(event["start"]), datetime.fromisoformat(event["end"])
                if (
                    start >= end
                    or start < datetime.fromisoformat(window["until"])
                    and end > datetime.fromisoformat(window["at"])
                ):
                    raise Fault("conflict")
                pending.append(
                    {
                        "kind": "换线" if event["wallId"] else "临时闭馆",
                        "start": start.strftime("%m-%d %H:%M"),
                        "end": end.strftime("%m-%d %H:%M"),
                    }
                )
            return {"special": bool(day["special"]), "hours": day["hours"], "events": pending[:4]}
        if name == "market":
            products, campaigns = await together(
                self.java.get("public/products", shopId=shop, size=20),
                self.java.get("public/campaigns", shopId=shop, size=20),
            )
            products_page = _PRODUCTS.validate_python(products["items"])
            campaigns_page = _CAMPAIGNS.validate_python(campaigns["items"])
            if any(item.shopId != shop for item in products_page + campaigns_page):
                raise Fault("conflict")
            offers = [p for p in products_page if p.remaining is None or p.remaining > 0]
            live = [c for c in campaigns_page if c.status == "LIVE" and c.remaining > 0]
            regular = [p.price for p in offers if p.type == "SINGLE"]
            if products["total"] <= 20 and min(regular, default=None) != candidate.minPrice:
                raise Fault("conflict")
            return {
                "available": len(offers),
                "active": len(live),
                "lowest": min((c.price for c in live), default=None),
                "upcoming": sum(c.status == "UPCOMING" for c in campaigns_page),
            }
        raise Fault("denied")

    def apply(self, name, shop, value):
        if name == "find_gyms":
            self.venues = value[:self.candidate_limit]
            self.truncated = len(value) > self.candidate_limit
        elif name == "my_passes":
            self.passes = value
        elif name == "confirm_gym":
            self.confirmed.add(shop)
            self.selected = shop
        else:
            {"calendar": self.calendar, "market": self.market, "peer_samples": self.samples}[name][
                shop
            ] = value
        if name in ("find_gyms", "my_passes") and self.searched:
            self.rank()

    def recent(self, wall):
        return bool(wall.lastReset and self.now - wall.lastReset <= timedelta(days=7))

    def wall_score(self, wall):
        prefs = self.plan.preferences
        return (
            "recent" in prefs and self.recent(wall),
            "balance" in prefs and matches_balance(wall),
            (wall.lastReset or datetime.min) if "recent" in prefs else datetime.min,
        )

    def score(self, pair):
        shop, wall = pair
        p = self.plan
        return (
            len(set(p.prefer_facilities) & set(shop.facilities)),
            p.prefer_budget is not None and shop.minPrice is not None and shop.minPrice <= p.prefer_budget,
            -self.distance_order[shop.id] if "near" in p.preferences else 0,
            -(shop.minPrice if shop.minPrice is not None else 1000001) if "cheap" in p.preferences else 0,
            *self.wall_score(wall),
            -self.distance_order[shop.id],
        )

    def check(self, shop):
        p = self.plan
        if shop.status != "OPEN":
            return "闭馆或营业未知", None
        walls = [w for w in shop.walls if not p.sport or w.sport == p.sport]
        usable = [w for w in walls if w.status == "OPEN"]
        if not usable:
            return ("换线" if any(w.status == "RESET" for w in walls) else "无可用墙区"), None
        if p.avoid_overhang:
            usable = [
                w
                for w in usable
                if w.style and not any(v in w.style for v in ("大仰角", "过顶", "屋檐"))
            ]
            if not usable:
                return "墙型不符", None
        # Java already filters at full precision. Its displayed 0.01 km can round up by 5 m.
        if p.km is not None and shop.distanceKm > p.km + 0.005:
            return "距离超限", None
        if not set(p.facilities).issubset(shop.facilities):
            return "缺少要求的设施", None
        if p.budget is not None and (shop.minPrice is None or shop.minPrice > p.budget):
            return "票价超预算或未知", None
        if self.passes is not None and shop.id not in self.passes:
            return "本人次卡不可用", None
        if p.alternatives and shop.id == self.memory.selected:
            return "已排除上一家", None
        if p.compare and self.memory.previous and shop.id not in self.memory.previous[:2]:
            return "不属于上轮前两家", None
        if p.reference and not p.compare and self.memory.previous:
            if [shop.id] != self.memory.previous[p.reference - 1 : p.reference]:
                return "不是所指候选", None
        return "", max(usable, key=self.wall_score)

    def rank(self):
        self.excluded.clear()
        self.ranked.clear()
        # The API orders by unrounded distance, then ID. Re-sorting on the displayed number
        # reverses valid near-ties when the closer shop happens to have a larger ID.
        self.distance_order = {row.id: i for i, row in enumerate(self.venues)}
        for row in self.venues:
            reason, wall = self.check(row)
            if reason:
                self.excluded[reason] += 1
            else:
                self.ranked.append((row, wall))
        self.ranked = sorted(self.ranked, key=self.score, reverse=True)[:self.rank_limit]

    def public_summary(self):
        return {
            "searched": self.searched,
            "checkedPass": self.passes is not None,
            "excluded": dict(self.excluded),
            "ranked": [
                {
                    "id": shop.id,
                    "price": shop.minPrice,
                    "km": shop.distanceKm,
                    "sport": wall.sport,
                    "balance": matches_balance(wall),
                    "recent": self.recent(wall),
                    "facilities": [
                        f
                        for f in self.plan.facilities + self.plan.prefer_facilities
                        if f in shop.facilities
                    ],
                }
                for shop, wall in self.ranked
            ],
        }

    def ready(self, shop):
        if not self.searched:
            return False
        if not self.ranked:
            return shop is None
        if shop not in self.confirmed or not self.pair(shop):
            return False
        if self.plan.compare and any(s.id not in self.confirmed for s, _ in self.ranked[:2]):
            return False
        return all((tool, shop) in self.seen for tool in self.required)
