"""Independent finite search to check the V2 optimizer on generated small instances.

Only the adapter imports planning code. The reference algorithm enumerates full
assignments, then checks all uses of each card together, without state merging.
"""
import argparse
import json
import random
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from types import SimpleNamespace

LABEL = {"TIME": "时间卡", "COUNT": "次卡", "SINGLE": "已有单次票"}
BASE = datetime(2026, 6, 10, 19)


def instance(seed):
    rng = random.Random(seed)
    dates = [BASE + timedelta(days=i) for i in range(rng.randint(2, 4))]
    minimum = rng.randint(1, len(dates))
    stores = [{i: rng.choice([50, 80, 98]) for i in (1, 2) if rng.random() < 0.8} for _ in dates]
    cards = []
    for key in range(rng.randint(1, 3)):
        kind = rng.choice(list(LABEL))
        cards.append(dict(key=str(key), type=kind, shopIds=rng.choice([[1], [2], [1, 2]]),
                          remaining={"SINGLE": 1, "TIME": None, "COUNT": rng.randint(1, 3)}[kind],
                          startsAt=BASE - timedelta(days=5),
                          expiresAt=BASE + timedelta(days=rng.randint(1, 4)),
                          activationDays=rng.choice([None, None, 1, 2, 7])))
    return dict(dates=dates, stores=stores, cards=cards, minimum=minimum,
                maximum=rng.randint(minimum, len(dates)), total=rng.choice([0, 50, 100, 150, None]),
                pay=rng.choice(["off", "prefer", "prefer", "required"]),
                kind=rng.choice(["ANY", "TIME", "COUNT"]))


def reference(dates, stores, cards, minimum, maximum, total, pay, kind):
    def possibilities(day):
        yield None
        for shop, price in stores[day].items():
            if pay != "required":
                yield (day, shop, price, None)
            if pay != "off":
                for i, c in enumerate(cards):
                    if shop not in c["shopIds"]:
                        continue
                    if pay == "required" and kind not in ("ANY", c["type"]):
                        continue
                    yield (day, shop, 0, i)

    def valid(visits):
        for i, card in enumerate(cards):
            use = [dates[v[0]] for v in visits if v[3] == i]
            if not use:
                continue
            if card["remaining"] is not None and len(use) > card["remaining"]:
                return False
            if not card["startsAt"] <= min(use) < card["expiresAt"]:
                return False
            end = card["expiresAt"]
            if card["activationDays"]:
                end = min(use) + timedelta(days=card["activationDays"])
            if max(use) >= end:
                return False
        return True

    best, floor, optimal = None, None, set()
    for path in product(*(possibilities(i) for i in range(len(dates)))):
        selected = [s for s in path if s is not None]
        if not (minimum <= len(selected) <= maximum) or not valid(selected):
            continue
        money = sum(v[2] for v in selected)
        floor = min(money, floor) if floor is not None else money
        if total is not None and money > total:
            continue
        value = (-len(selected), money)
        if best is None or value < best:
            best, optimal = value, set()
        if value == best:
            optimal.add(tuple((day, shop, cost, LABEL[cards[i]["type"]] if i is not None else "单次票")
                              for day, shop, cost, i in selected))
    return floor, optimal or {()}


def candidate(dates, stores, cards, **settings):
    from assistant.copilot.planner import Benefit, solve
    from assistant.copilot.state import Slot, Summary

    state = Summary(**settings)
    days = []
    for day, shops in zip(dates, stores):
        slot = Slot(day=day.date(), start=day.hour * 60)
        ranks = [(SimpleNamespace(id=s, minPrice=p), SimpleNamespace(id=s)) for s, p in shops.items()]
        benefits = [Benefit(**c, eligible=day < c["expiresAt"]) for c in cards
                    if c["activationDays"] or day < c["expiresAt"]]
        days.append(SimpleNamespace(slot=slot, ranked=ranks, benefits=benefits, memory=state,
                                    plan=slot.bind(state.plan)))
    visits, floor, transitions = solve(days, state)
    selected = tuple((days.index(v.choices), v.shop, v.cost, v.payment) for v in visits)
    return floor, selected, transitions


def evaluate(seed):
    kwargs = instance(seed)
    floor, options = reference(**kwargs)
    actual, selected, transitions = candidate(**kwargs)
    match = floor == actual and selected in options
    return dict(seed=seed, match=match, minimum=floor, quoted=actual, selected=selected,
                transitions=transitions, exampleOptimal=min(options))


def main():
    parser = argparse.ArgumentParser(description="小规模穷举对照动态规划。使用合成输入，不调用服务。")
    parser.add_argument("--samples", type=int, default=500)
    parser.add_argument("--seed", type=int, default=1227)
    parser.add_argument("--output", type=Path, default=Path(".run/planner-checks.jsonl"))
    args = parser.parse_args()
    if args.samples <= 0:
        parser.error("样本数量必须为正整数")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    matched = 0
    with args.output.open("x", encoding="utf-8") as out:
        for seed in range(args.seed, args.seed + args.samples):
            row = evaluate(seed)
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=out)
            matched += row["match"]
    print(f"{matched}/{args.samples} 组最优费用与权益分配吻合")
    if matched < args.samples:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
