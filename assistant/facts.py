"""Strict tool surface, projection and recommendation policy. Java owns all business state."""
from collections import Counter
from datetime import datetime, timedelta
from math import inf
import re
from .transport import Failure


def _tool(name, description, properties=None):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "additionalProperties": False,
                       "properties": properties or {}, "required": list(properties or {})}}}


FIND = _tool("find_gyms", "查询本次指定城市和整段时间的公开岩馆及墙区，按要求筛选，返回最多 8 个候选的摘要。")
PASSES = _tool("my_passes", "核对本次到访时本人可用的次卡，与已查或后查的候选取交集。无需身份参数。")
SAMPLES = _tool("peer_samples", "按候选 id 查看该攀岩类型的岩友反馈样本量和静态平衡标签计数。已指定水平时仅看该水平。",
                {"id": {"type": "integer", "minimum": 1}})
DETAIL = _tool("confirm_gym", "按候选 id 复核最合适的一家，确认列表与最新详情一致。",
               {"id": {"type": "integer", "minimum": 1}})


def _number(value):
    return type(value) in (int, float) and 0 <= value < inf


def _label(value):
    # These labels are displayed as quoted text, never sent to the model or used in commands.
    return re.sub(r"[^一-鿿a-zA-Z0-9 ·•._/（）()-]", "", " ".join(value.split()))[:80] or "名称见详情"


def _project(shop, plan, now):
    price = shop["minPrice"]
    if (shop["city"].removesuffix("市") != plan.city or type(shop["id"]) is not int
            or shop["status"] not in {"OPEN", "CLOSED", "UNKNOWN"}
            or not _number(shop["distanceKm"]) or (price is not None and not _number(price))):
        raise Failure("conflict")
    seen = set()
    walls = []
    for wall in shop["walls"]:
        if wall["id"] in seen or wall["status"] not in {"OPEN", "CLOSED", "UNKNOWN", "RESET"}:
            raise Failure("conflict")
        seen.add(wall["id"])
        if plan.sport and wall["sport"] != plan.sport:
            continue
        last = wall.get("lastReset")
        if last and datetime.fromisoformat(last) > now:
            raise Failure("conflict")
        walls.append({"id": wall["id"], "name": _label(wall["name"]), "sport": wall["sport"],
                      "balance": any(k in (wall.get("style") or "") for k in ("平衡", "缓板", "静态")),
                      "status": wall["status"], "last": last})
    return {"id": shop["id"], "name": _label(shop["name"]), "price": price,
            "status": shop["status"], "km": shop["distanceKm"], "walls": walls}


def _passes(rows, at):
    result = {}
    for row in rows:
        if type(row["remaining"]) is not int or row["remaining"] < 1:
            raise Failure("conflict")
        # Fail closed on contradictory evidence; never derive dates or credit from purchase history.
        if datetime.fromisoformat(row["expiresAt"]) <= at:
            raise Failure("conflict")
        for shop_id in row["shopIds"]:
            if type(shop_id) is not int:
                raise Failure("bad_data")
            result.setdefault(shop_id, (row["remaining"], row["expiresAt"]))
    return result


class Facts:
    def __init__(self, java, plan, now, deadline):
        self.java, self.plan, self.now, self.deadline = java, plan, now, deadline
        self.tools = [FIND, DETAIL, SAMPLES] + ([PASSES] if plan.card else [])
        self.shops = None
        self.passes = None
        self.confirmed = set()
        self.feedback = {}
        self.rejected = Counter()
        self.candidates = []

    def read(self, name, args):
        if type(args) is not dict:
            raise Failure("bad_arguments")
        window = self.plan.window()
        if name == "my_passes" and not self.plan.card:
            raise Failure("denied")
        if name == "find_gyms" and not args:
            data = self.java.get("public/shops", {**window, "city": self.plan.city}, deadline=self.deadline)
            self.shops = [_project(shop, self.plan, self.now) for shop in data]
            if len({s["id"] for s in self.shops}) != len(self.shops):
                raise Failure("conflict")
        elif name == "my_passes" and not args:
            data = self.java.get("guide/cards", {"at": window["at"]}, deadline=self.deadline)
            self.passes = _passes(data, self.plan.start)
        elif name in ("confirm_gym", "peer_samples") and set(args) == {"id"} and type(args["id"]) is int:
            pair = next((pair for pair in self.candidates[:8] if pair[0]["id"] == args["id"]), None)
            if pair is None:
                raise Failure("bad_arguments")
            item, wall = pair
            if name == "peer_samples":
                return self._groups(item["id"], wall["sport"])
            data = self.java.get(f'public/shops/{item["id"]}', window, deadline=self.deadline)
            if _project(data, self.plan, self.now) != item:
                raise Failure("conflict")
            self.confirmed.add(item["id"])
            return {"confirmed": item["id"]}
        else:
            raise Failure("bad_arguments")
        self._rank()
        return {"searched": self.shops is not None, "checkedPass": self.passes is not None,
                "excluded": dict(self.rejected), "ranked": [
                    {"id": s["id"], "price": s["price"], "sport": w["sport"],
                     "lastReset": w["last"], "balance": w["balance"]}
                    for s, w in self.candidates[:8]]}

    def _groups(self, shop_id, sport):
        result = self.java.get(f"shops/{shop_id}/reviews", deadline=self.deadline)
        discipline = "BOULDER" if sport == "抱石" else "ROPE"
        samples = matches = 0
        for group in result["groups"]:
            if group["discipline"] != discipline or (self.plan.grade and self.plan.grade != group["level"]):
                continue
            count, tags = group["samples"], group["tags"].get("静态平衡", 0)
            if type(count) is not int or type(tags) is not int or not 0 <= tags <= count:
                raise Failure("bad_data")
            samples += count
            matches += tags
        self.feedback[shop_id] = {"samples": samples, "balanceTags": matches}
        return self.feedback[shop_id]

    def ready(self):
        if not self.candidates:
            return True
        first = self.candidates[0][0]["id"]
        return first in self.confirmed and (not self.plan.feedback or first in self.feedback)

    def _score(self, wall):
        return (bool(self.plan.recent and self._recent(wall)), self.plan.balance and wall["balance"],
                (wall["last"] or "") if self.plan.recent else "")

    def _recent(self, wall):
        return wall["last"] and self.now - datetime.fromisoformat(wall["last"]) <= timedelta(days=7)

    def _rank(self):
        self.rejected.clear()
        self.candidates.clear()
        for shop in self.shops or []:
            walls = [wall for wall in shop["walls"] if wall["status"] == "OPEN"]
            if shop["status"] != "OPEN":
                self.rejected["闭馆或营业未知"] += 1
            elif not walls:
                resetting = any(wall["status"] == "RESET" for wall in shop["walls"])
                self.rejected["换线" if resetting else "无可用墙区"] += 1
            elif self.plan.budget is not None and (shop["price"] is None or shop["price"] > self.plan.budget):
                self.rejected["票价超出预算或未知"] += 1
            elif self.passes is not None and shop["id"] not in self.passes:
                self.rejected["本人次卡不可用"] += 1
            else:
                self.candidates.append((shop, max(walls, key=self._score)))
        # Stable tie-breaker: Java's distance order, then id as supplied.
        self.candidates.sort(key=lambda item: self._score(item[1]), reverse=True)

    def render(self):
        p = self.plan
        if self.shops is None or (p.card and self.passes is None):
            raise Failure("incomplete")
        title = f"{p.city} · 北京时间 {p.start:%Y-%m-%d %H:%M}–{p.end:%H:%M}"
        if len(self.shops) >= 50:
            title += "（仅对比最近 50 家）"
        if not self.candidates:
            reasons = "、".join(f"{k} {v} 家" for k, v in self.rejected.items()) or "该城市没有公开岩馆"
            return f"{title}\n没有符合全部条件的馆。{reasons}。可以换个时段或放宽条件。", None
        shop, wall = self.candidates[0]
        if not self.ready():
            raise Failure("incomplete")
        price = "单次票价未知" if shop["price"] is None else f'单次票 {shop["price"]:g} 元起'
        if p.budget is not None:
            price += f"，在 {p.budget} 元预算内"
        lines = [title, f'首选「{shop["name"]}」。整段时间计划营业，{wall["sport"]}区「{wall["name"]}」计划开放。{price}。']
        if p.card:
            remaining, expires = self.passes[shop["id"]]
            lines.append(f"按入场时间核对，你有可用次卡，其中一张还剩 {remaining} 次，当前截止时间为 {expires.replace('T', ' ')}。")
        if wall["last"]:
            when = "近 7 天内已换线" if self._recent(wall) else "上次换线已超过 7 天"
            lines.append(f'{when}，完成于 {wall["last"][:16].replace("T", " ")}。')
        elif p.recent:
            lines.append("暂时查不到已完成的换线记录。")
        if self.rejected["换线"]:
            lines.append(f'另有 {self.rejected["换线"]} 家虽计划营业，但目标墙区这时在换线，已排除。')
        if p.balance:
            lines.append("商家标注的墙型适合尝试平衡练习。" if wall["balance"] else "商家未标明适合平衡练习的墙型。")
        if group := self.feedback.get(shop["id"]):
            level = f" {p.grade} 水平" if p.grade else ""
            lines.append(f'{wall["sport"]}{level}岩友的有效评价有 {group["samples"]} 条，其中 {group["balanceTags"]} 条标注「静态平衡」。')
        level = f"适合 {p.grade} 的" if p.grade else ""
        route = level + ("静态平衡" if p.balance else "") or "特定"
        lines.append(f"没有逐条线路数据，不能保证有{route}线路。以上为排期，出发前请向前台确认现场情况。")
        return "\n".join(lines), shop["id"]
