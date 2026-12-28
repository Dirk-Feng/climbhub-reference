"""V2.1 evidence selection. Keep V2's frozen retrieval implementation intact."""

from __future__ import annotations

from functools import lru_cache

from .index import CACHE, DOCS
from .retrieve import current

FIELDS = ("id", "doc_id", "title", "section", "text", "source", "version")


class Library:
    """One immutable snapshot per turn, including an exact chapter lookup."""

    def __init__(self, retriever):
        self.engine = retriever
        self.by_id = {row["id"]: row for row in retriever.rows}
        self.by_section = {}
        for row in retriever.rows:
            self.by_section.setdefault((row["doc_id"], row["section"]), []).append(row)

    def verified(self, rows):
        """Reject stale/mixed-up MCP hits. Never display text supplied by a model."""
        checked = []
        for item in rows:
            original = self.by_id.get(item.get("id"))
            if original and all(original[k] == item.get(k) for k in FIELDS):
                checked.append(
                    dict(
                        original,
                        score=float(item["score"]),
                        ranks=item.get("ranks", {}),
                        method=item["method"],
                    )
                )
        return checked

    def chapter(self, doc, section):
        matches = self.by_section.get((doc, section), [])
        # An editor can split a chapter into longer windows. A course anchor
        # must not silently quote just its first half, omitting safety limits.
        if len(matches) != 1:
            return None
        return dict(matches[0], method="chapter", score=1.0, ranks={"chapter": 1})


@lru_cache(maxsize=2)
def _snapshot(key):
    return Library(current(key))


def library():
    docs = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(DOCS.glob("*.md")))
    index = CACHE / "heading.db"
    return _snapshot((docs, index.stat().st_mtime_ns if index.exists() else None))
