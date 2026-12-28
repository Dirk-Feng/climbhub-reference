"""V1 guide wire contract. No remote model or live credentials."""
import unittest
from datetime import date, datetime
from types import SimpleNamespace

from pydantic import ValidationError

from assistant.runtime.schema import Fault, Plan
from assistant.runtime.tools import Evidence, Venue


def venue(key):
    return {
        "id": key, "name": "样本馆", "city": "杭州", "status": "OPEN", "distanceKm": 1,
        "minPrice": 60, "facilities": [], "walls": [],
        "hours": [f"{i:02}:00–{i:02}:30" for i in range(17)],
    }


class Contract(unittest.IsolatedAsyncioTestCase):
    def test_overnight_plus_sixteen_ranges(self):
        row = venue(1)
        self.assertEqual(17, len(Venue.model_validate(row).hours))
        row["hours"].append("17:00–17:30")
        with self.assertRaises(ValidationError):
            Venue.model_validate(row)

    def test_display_rounding_keeps_database_distance_filter_and_order(self):
        plan = Plan(city="杭州", day=date(2026, 6, 11), km=1.236, preferences=["near"])
        facts = Evidence(None, plan, datetime(2026, 6, 10), None)
        rows = []
        for key, distance in [(9,1.24),(1,1.24),(3,1.25)]:
            row = venue(key)
            row.update(distanceKm=distance, walls=[{"id":8, "name":"南墙", "sport":"抱石",
                "style":"平衡", "status":"OPEN", "lastReset":None}])
            rows.append(Venue.model_validate(row))
        facts.apply("find_gyms", None, rows)
        self.assertEqual([9,1], [r.id for r,_ in facts.ranked])
        self.assertEqual(1, facts.excluded["距离超限"])

    async def test_exactly_full_page_vs_extra_candidate(self):
        for count in (25, 26):
            class Catalog:
                async def get(self, path, **query):
                    self.query = query
                    return [venue(i + 1) for i in range(min(count, query["size"]))]

            plan = SimpleNamespace(city="杭州", km=None, window=dict, card=False, sport=None)
            catalog = Catalog()
            facts = Evidence(catalog, plan, datetime(2026, 6, 10), None)
            facts.apply("find_gyms", None, await facts.fetch("find_gyms", None))
            self.assertEqual(25, len(facts.venues))
            self.assertEqual(count > 25, facts.truncated)
            self.assertEqual(25, sum(facts.excluded.values()))

    async def test_city_alias_and_calendar_recheck(self):
        shop = venue(1)
        shop["walls"] = [{"id": 8, "name": "南墙", "sport": "抱石", "style": "平衡",
                          "status": "OPEN", "lastReset": None}]
        day = {"date": "2026-06-11", "special": False, "hours": shop["hours"],
               "status": "OPEN", "events": []}

        class Catalog:
            async def get(self, path, **query):
                if path == "public/shops":
                    return [shop]
                if path == "public/shops/1" and query.get("summary") is True:
                    return shop
                if path == "public/shops/1/calendar":
                    return [day]
                raise AssertionError(path)

        plan = Plan(city="杭州市", day=date(2026, 6, 11))
        facts = Evidence(Catalog(), plan, datetime(2026, 6, 10), None)
        facts.apply("find_gyms", None, await facts.fetch("find_gyms", None))
        self.assertEqual({"confirmed": 1}, await facts.fetch("confirm_gym", 1))
        self.assertEqual(17, len((await facts.fetch("calendar", 1))["hours"]))
        day.update(special=True, hours=["13:00–16:00"])
        self.assertEqual(["13:00–16:00"], (await facts.fetch("calendar", 1))["hours"])
        shop["city"] = "苏州"
        with self.assertRaises(Fault):
            await facts.fetch("find_gyms", None)
