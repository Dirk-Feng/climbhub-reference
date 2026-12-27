"""Bounded chronological search. A credit is identified only for the current turn."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import Field, StrictInt, TypeAdapter

from assistant.facts import _label
from assistant.runtime.schema import Fault, Identifier, Strict
from assistant.runtime.tools import Evidence

from .state import PAY_LABEL


class Benefit(Strict):
    key: str = Field(min_length=1, max_length=128)
    type: Literal["TIME", "SINGLE", "COUNT"]
    remaining: StrictInt | None
    startsAt: datetime | None = None
    expiresAt: datetime
    shopIds: list[Identifier]
    activationDays: int | None = Field(default=None, ge=1, le=36500)
    eligible: bool = True


async def wallet(java, window):
    rows = await java.get("guide/benefits", at=window["at"])
    cards = TypeAdapter(list[Benefit]).validate_python(rows)
    if len(cards) > 256 or len({c.key for c in cards}) != len(cards):
        raise Fault("conflict")
    for c in cards:
        if (
            (c.type == "TIME") != (c.remaining is None)
            or c.remaining is not None
            and c.remaining <= 0
        ):
            raise Fault("bad_data")
    return cards


PAGE_SIZE = 25
PAGE_LIMIT = 8
MODEL_LIMIT = 8
TRANSITION_LIMIT = 30000


class Choices(Evidence):
    # An older peer without X-Has-More cannot prove a full last page is complete.
    rank_limit = candidate_limit = PAGE_SIZE * PAGE_LIMIT
    projection = "compact"

    async def fetch(self, name, shop):
        if name != "find_gyms":
            return await super().fetch(name, shop)
        rows = []
        seen = set()
        for page in range(1, PAGE_LIMIT + 1):
            batch = await self.read_page(page, PAGE_SIZE)
            self.pages = page
            for row in batch:
                if row.id in seen or (rows and row.distanceKm < rows[-1].distanceKm):
                    raise Fault("conflict")
                seen.add(row.id)
                rows.append(row)
            if self.more is False or len(batch) < PAGE_SIZE:
                break
        return rows

    def apply(self, name, shop, value):
        super().apply(name, shop, value)
        if name == "find_gyms":
            self.truncated = len(value) >= self.rank_limit and self.more is not False

    def __init__(self, java, plan, now, turn, slot):
        super().__init__(java, slot.bind(plan), now, turn.memory)
        self.slot = slot
        self.benefits = []
        self.profile = turn.profile

    def check(self, shop):
        reason, wall = super().check(shop)
        if reason:
            return reason, None
        if self.memory.wall_type and self.memory.wall_type not in wall.style:
            return "墙型不符", None
        return reason, wall

    def wall_score(self, wall):
        requested = self.memory.wall_type
        pref = self.profile
        use = pref.enabled and "wall" not in self.memory.ignore
        return (
            bool(requested and requested in wall.style),
            bool(use and pref.wall and pref.wall in wall.style),
            not (use and pref.avoidOverhang and "大仰角" in wall.style),
            *super().wall_score(wall),
        )


@dataclass(frozen=True)
class Visit:
    choices: Choices
    shop: int
    cost: int
    payment: str = "单次票"
    remaining: int | None = None
    expires: datetime | None = None

    def quote(self):
        return {
            "cost": self.cost,
            "payment": self.payment,
            "remaining": self.remaining,
            "expiresAt": self.expires.isoformat(timespec="minutes")
            if self.expires
            else None,
        }

    def describe(self):
        p = self.choices.plan
        shop, wall = self.choices.pair(self.shop)
        return dict(
            date=str(p.day),
            start=p.window()["at"][-5:],
            end=p.window()["until"][-5:],
            shopId=self.shop,
            shop=_label(shop.name),
            wallId=wall.id,
            wall=_label(wall.name),
            price=shop.minPrice,
            **self.quote(),
        )


def payments(facts, shop, ledger, *, only=...):
    """Expand all feasible ways to pay. Ledger values are (uses, simulated expiry)."""
    memory = facts.memory
    at = datetime.fromisoformat(facts.plan.window()["at"])
    for card in facts.benefits if only is ... else [only] if only is not None else []:
        if memory.pay == "off" or shop.id not in card.shopIds:
            continue
        if memory.pay == "required" and memory.kind not in ("ANY", card.type):
            continue
        used, expiry = ledger.get(card.key, (0, card.expiresAt))
        if (
            (card.startsAt and at < card.startsAt)
            or at >= expiry
            or not used
            and not card.eligible
        ):
            continue
        if card.remaining is not None and used >= card.remaining:
            continue
        if not used and card.activationDays:
            expiry = at + timedelta(days=card.activationDays)
        left = None if card.remaining is None else card.remaining - used - 1
        label = {"COUNT": "次卡", "SINGLE": "已有单次票", "TIME": "时间卡"}[card.type]
        yield (
            Visit(facts, shop.id, 0, label, left, expiry),
            {**ledger, card.key: (used + 1, expiry)},
        )
    if (
        (only is ... or only is None)
        and memory.pay != "required"
        and shop.minPrice is not None
    ):
        yield Visit(facts, shop.id, shop.minPrice), ledger


def preference(visit):
    m = visit.choices.memory
    return int(
        m.pay == "prefer"
        and (
            visit.payment == "单次票"
            if m.kind == "ANY"
            else visit.payment != PAY_LABEL[m.kind]
        )
    )


def shortlist(facts):
    result = []
    for shop, _ in facts.ranked:
        options = list(payments(facts, shop, {}))
        if options and facts.memory.extra_limit is not None:
            options = [
                pair for pair in options if pair[0].cost <= facts.memory.extra_limit
            ]
            if not options:
                facts.excluded["新增费用超过预算"] += 1
                continue
        if options:
            result.append(
                min((v for v, _ in options), key=lambda v: (v.cost, preference(v)))
            )
        else:
            facts.excluded["无适用权益或票价未知"] += 1
    return sorted(
        result, key=lambda v: (v.cost != 0 and facts.memory.pay != "off", preference(v))
    )


def solve(days, memory, fixed=False):
    """Minimize new cost per session count. Merge states with identical future resources."""
    snapshots = {}
    for f in days:
        for c in f.benefits:
            if snapshots.setdefault(
                c.key, c.model_dump(exclude={"eligible"})
            ) != c.model_dump(exclude={"eligible"}):
                raise Fault("conflict")
    paths = {(0, ()): (0, (0, 0), [], {})}
    transitions = 0
    for facts in days:
        next_paths = {}
        old = next((v for v in memory.previous_plan if v.slot == facts.slot), None)
        # Among shops with identical future resource effects, retain just the
        # cheapest cash offer and best-ranked eligible shop per instrument.
        # Eligibility at this time is ledger-dependent. Do not prune inactive cards.
        options = {}
        for rank, (shop, wall) in enumerate(facts.ranked):
            if fixed and old and (shop.id, wall.id) != (old.shop, old.wall):
                continue
            if (
                memory.pay != "required"
                and shop.minPrice is not None
                and (None not in options or options[None][1].minPrice > shop.minPrice)
            ):
                options[None] = (rank, shop, None)
            if memory.pay != "off":
                for c in facts.benefits:
                    if memory.pay == "required" and memory.kind not in ("ANY", c.type):
                        continue
                    if c.key not in options and shop.id in c.shopIds:
                        options[c.key] = (rank, shop, c)
        for (n, _), (total, penalty, visits, ledger) in paths.items():

            def keep(money, score, items, state, next_paths=next_paths):
                key = (len(items), tuple(sorted(state.items())))
                existing = next_paths.get(key)
                if existing is None or (money, score) < existing[:2]:
                    next_paths[key] = (money, score, items, state)

            if n < memory.maximum:
                for rank, shop, card in options.values():
                    transitions += 1
                    if transitions > TRANSITION_LIMIT:
                        raise Fault("search_budget")
                    for visit, state in payments(facts, shop, ledger, only=card):
                        score = (penalty[0] + preference(visit), penalty[1] + rank)
                        keep(total + visit.cost, score, visits + [visit], state)
            if not fixed or not old:
                keep(total, penalty, visits, ledger)
        paths = next_paths
    feasible = [v for (n, _), v in paths.items() if n >= memory.minimum]
    best = sorted(feasible, key=lambda v: (-len(v[2]), v[0], v[1]))
    cheapest = min((v[0] for v in feasible), default=None)
    within = [v for v in best if memory.total is None or v[0] <= memory.total]
    return within[0][2] if within else [], cheapest, transitions
