"""In-process implementation of the public Java GET and capability contracts."""

import json
import re
import secrets
from datetime import datetime
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:18740/api/"
WORLD = json.loads((HERE / "world.json").read_text(encoding="utf-8"))
PRIVATE = "guide/benefits"


def cases():
    with (HERE / "suite.jsonl").open(encoding="utf-8") as file:
        return [json.loads(line) for line in file]


class World:
    def __init__(self, case, index, revoked=False):
        self.large = case.get("large")
        self.count = self.large["n"] if self.large else len(WORLD["shops"])
        self.event = case["events"][index] if case.get("events") else ""
        self.reads = []
        self.cards = []
        for name in case.get("wallet", []):
            self.cards.append(WORLD["wallets"][name])
        if self.large and self.large["mode"] == "count":
            self.cards.append(
                ["COUNT", self.large["target"], self.large.get("balance", 1), "07-15T13:00", None]
            )
        has_access = bool(self.cards) and not revoked
        if self.event == "drain":
            self.cards = []
        self.grant = secrets.token_urlsafe(32) if has_access else None

    def shop(self, number, at):
        if not 1 <= number <= self.count:
            raise ValueError("No such venue")
        status = wall = "OPEN"
        if self.large:
            spec = WORLD["large"]
            target, mode = self.large["target"], self.large["mode"]
            price = spec["lastPrice"] if number == target and mode == "cheap" else spec["price"]
            facilities = list(spec["facilities"])
            if number == target and mode == "parking":
                facilities.append("停车场")
            if number < target and mode == "closed":
                status = wall = "CLOSED"
            if number < target and mode == "reset":
                wall = "RESET"
            name = spec["name"].format(n=number)
            km = number / 10
        else:
            spec = WORLD["shops"][number - 1]
            name, km, price = spec["name"], spec["km"], spec["price"]
            facilities = spec["facilities"]
            if number == 1:
                if self.event == "closure":
                    status = wall = "CLOSED"
                if self.event == "price":
                    price = 127
                if self.event == "reset" and at.startswith("2026-06-12"):
                    wall = "RESET"
        return {
            "id": number,
            "name": name,
            "distanceKm": km,
            "minPrice": price,
            "facilities": facilities,
            "city": WORLD["city"],
            "status": status,
            "hours": ["09:00–22:00"] if status == "OPEN" else [],
            "walls": [
                {
                    "id": number + 1000,
                    "name": spec["wall"],
                    "sport": WORLD["sport"],
                    "style": spec["style"],
                    "status": wall,
                    "lastReset": None,
                }
            ],
        }

    def benefits(self, at):
        moment = datetime.fromisoformat(at)
        for i, (kind, shop, count, expiry, days) in enumerate(self.cards):
            end = "2026-" + expiry
            valid = moment < datetime.fromisoformat(end)
            if not valid and not days:
                continue
            yield {
                "key": f"{i + 1:064x}",
                "type": kind,
                "remaining": count,
                "shopIds": [shop],
                "expiresAt": end,
                "startsAt": "2026-06-01T09:00",
                "activationDays": days,
                "eligible": valid,
            }

    def read(self, request):
        if request.method != "GET" or not str(request.url).startswith(BASE):
            return httpx.Response(403)
        path = request.url.path.removeprefix("/api/")
        query = dict(request.url.params)
        record = {"path": path, "params": query, "status": 403}
        self.reads.append(record)
        auth = request.headers.get("authorization")
        at = query.get("at", "")
        if (
            path == PRIVATE
            and self.grant
            and auth == "Bearer " + self.grant
            and set(query) == {"at"}
        ):
            body = list(self.benefits(at))
        elif auth or path.startswith("guide/"):
            return httpx.Response(403)
        elif path == "public/clock":
            body = {"fixed": True, "now": WORLD["clock"]}
        elif path == "public/shops":
            page = int(query.get("page", "1"))
            size = int(query.get("size", "25"))
            if page < 1 or not 1 <= size <= 25:
                record["status"] = 400
                return httpx.Response(400)
            start = (page - 1) * size
            city = query.get("city", WORLD["city"]).removesuffix("市")
            body = []
            if city == WORLD["city"]:
                for n in range(start + 1, min(self.count, start + size) + 1):
                    shop = self.shop(n, at)
                    if shop["distanceKm"] <= float(query.get("km", "inf")):
                        body.append(shop)
        elif re.fullmatch(r"public/shops/[1-9]\d*", path):
            num = int(path.split("/")[-1])
            if num > self.count:
                record["status"] = 404
                return httpx.Response(404)
            body = self.shop(num, at)
        elif path in ("public/products", "public/campaigns"):
            body = []
        elif re.fullmatch(r"shops/[1-9]\d*/reviews", path):
            body = {"groups": []}
        else:
            record["status"] = 404
            return httpx.Response(404)
        out = httpx.Response(200, json=body)
        record.update(
            status=200, bytes=len(out.content), n=len(body) if isinstance(body, list) else 1
        )
        return out
