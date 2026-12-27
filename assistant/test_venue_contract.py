"""V1 guide wire contract. No remote model or live credentials."""
import unittest
from datetime import datetime
from types import SimpleNamespace

from pydantic import ValidationError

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
