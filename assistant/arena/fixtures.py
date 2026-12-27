"""Public Java reads, plus explicitly simulated private and changed-state snapshots.

The benchmark never asks Java for a login token or changes demo data. Only local
public reads are forwarded. The capability is a dummy accepted by this transport
for one turn and must not be sent to a real endpoint.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:18740/api/"
DAY = "2026-06-"
CLOCK = DAY + "10T10:00"
DATA = Path(__file__).parent
PUBLIC = re.compile(r"/api/(?:public/(?:clock|shops(?:/\d+(?:/calendar)?)?|campaigns|products)|shops/\d+/reviews)")
PRIVATE = {"/api/guide/cards", "/api/guide/benefits"}


def read_cases(split):
    return [json.loads(line) for line in (DATA / "agent" / f"{split}.jsonl").read_text(
        encoding="utf-8"
    ).splitlines()]


def wallet(name):
    """Only seed is unactivated. Every planned visit precedes its activation cutoff."""
    count = dict(type="COUNT", shopIds=[2], remaining=1, expiresAt="2026-07-09T12:00:00",
                 startsAt=DAY+"01T12:00:00", activationDays=None, eligible=True)
    month = dict(count, type="TIME", shopIds=[1], remaining=None)
    return {
        None: [],
        "empty": [],
        "seed": [dict(count, remaining=5, startsAt=DAY+"09T12:00:00", activationDays=60)],
        "one": [count],
        "pair": [count, count],
        "month": [month],
        "expires": [dict(month, expiresAt=DAY+"11T15:00:00")],
        "boundary": [dict(month, expiresAt=DAY+"12T19:00:00")],
        "both": [count, dict(month, expiresAt=DAY+"11T15:00:00")],
    }[name]


def overlay(change, at, shop):
    """Apply the same event to search, confirmation and independent fact checks."""
    if change == "reset" and shop["id"] == 1 and at.startswith((DAY+"11", DAY+"12")):
        for w in shop["walls"]:
            if w["sport"] == "抱石":
                w["status"] = "RESET"
    if change == "closure" and shop["id"] == 2 and at.startswith(DAY+"12"):
        shop["status"] = "CLOSED"
        for w in shop["walls"]:
            w["status"] = "CLOSED"
    if change == "price" and shop["id"] == 1:
        shop["minPrice"] = 98


class Snapshot:
    def __init__(self, client):
        self.client = client
        self.start({}, 0)

    def start(self, case, index):
        self.reads = []
        self.change = case.get("change") if index else None
        name = case.get("wallet")
        self.wallet = name[index] if isinstance(name, list) else name
        self.benefits = wallet(self.wallet)
        self.grant = secrets.token_urlsafe(32) if self.wallet else None

    async def lookup(self, url):
        """Fetch independently of assistant I/O, constraint, calendar and price code."""
        if not PUBLIC.fullmatch(url.path) or url.copy_with(path="/api/", query=None) != httpx.URL(BASE):
            raise ValueError("not a public demo URL")
        res = await self.client.get(url)
        res.raise_for_status()
        data = res.json()
        if self.change and re.fullmatch(r"/api/public/shops(?:/\d+)?", url.path):
            for shop in data if isinstance(data, list) else [data]:
                overlay(self.change, url.params["at"], shop)
        return data

    def cards(self, at, counts_only):
        point = datetime.fromisoformat(at)
        for i, card in enumerate(self.benefits):
            if counts_only and card["type"] != "COUNT":
                continue
            if point >= datetime.fromisoformat(card["expiresAt"]):
                continue
            if card["startsAt"] and point < datetime.fromisoformat(card["startsAt"]):
                continue
            if counts_only:
                yield {k: card[k] for k in ("shopIds", "remaining", "expiresAt")}
            else:
                yield dict(card, key=f"{i+1:064x}")

    async def read(self, request):
        path = request.url.path
        self.reads.append(dict(path=path, params=dict(request.url.params)))
        if request.method != "GET":
            return httpx.Response(405)
        auth = request.headers.get("Authorization")
        if path in PRIVATE:
            if (not self.grant or auth != f"Bearer {self.grant}"
                    or list(request.url.params.keys()) != ["at"]):
                return httpx.Response(403)
            data = list(self.cards(request.url.params["at"], path.endswith("/cards")))
        elif not auth and PUBLIC.fullmatch(path):
            data = await self.lookup(request.url)
        else:
            return httpx.Response(403)
        return httpx.Response(200, json=data)

    async def check_seed(self):
        clock = await self.lookup(httpx.URL(BASE+"public/clock"))
        if not clock.get("fixed") or not clock["now"].startswith(CLOCK):
            raise ValueError("请先启用 2026-06-10 10:00 固定时钟")
        shops = await self.lookup(httpx.URL(BASE+"public/shops", params=dict(
            city="杭州", page=1, size=25, at=DAY+"11T15:00", until=DAY+"11T16:00"
        )))
        if {s["id"]: s["minPrice"] for s in shops} != {1: 88, 2: 98, 3: 118, 4: 128}:
            raise ValueError("请先恢复初始演示数据，馆点或票价与基线不同")
