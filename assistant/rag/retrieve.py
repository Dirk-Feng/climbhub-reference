"""Chinese lexical retrieval; one passage per source document."""

from collections import Counter
from functools import lru_cache
from math import log
import os
import re
import unicodedata

from .index import CACHE, DOCS, build, read_index

ALIASES = {
    "小脚点": ("脚尖站不住", "微小脚点", "不敢踩", "小点踩", "豆子点"),
    "安静脚": ("脚法", "踢墙", "静音脚", "脚步声", "无声脚"),
    "重心转移": ("移重", "移髋", "重心移动"),
    "静态平衡": ("站不稳", "三点支撑", "静力平衡"),
    "缓板": ("slab", "正板", "斜板"),
    "直墙": ("垂壁", "垂直墙"),
    "仰角": ("负角", "overhang", "倒板"),
    "旗式": ("flagging", "旗杆", "旗帜", "插旗"),
    "开门": ("barn door", "摆出去"),
    "圆包": ("sloper", "馒头点"),
    "捏点": ("pinch", "捏握"),
    "小边": ("crimp", "扣点"),
    "勾脚跟": ("heel hook", "挂脚跟", "钩脚跟"),
    "勾脚尖": ("toe hook", "钩脚尖"),
    "摩擦踩点": ("蹭墙", "抹墙", "smear"),
    "动态": ("dyno", "跳抓"),
    "读线": ("读图", "预读", "看线路"),
    "换线": ("定线", "改线"),
    "恢复": ("休整", "休息日"),
    "热身": ("暖身", "开爬前"),
    "攀岩鞋": ("岩鞋", "鞋码"),
    "抱石": ("bouldering",),
}


def rewrite(query):
    query = unicodedata.normalize("NFKC", query).lower()
    return " ".join(
        [query]
        + [
            term
            for term, aliases in ALIASES.items()
            if term not in query and any(a in query for a in aliases)
        ]
    )


def terms(text):
    # Character bigrams keep unseen Chinese compounds searchable. Avoid the
    # spurious overlap caused by single function words in unrelated questions.
    text = re.sub("[的不总也了我他是很在上常要会能这那]", " ", text)
    for run in re.findall(r"[\u3400-\u9fff]+|[a-z0-9]+(?:\.\d+)?", text.lower()):
        if run.isascii():
            yield run
        else:
            for n in (2, 3):
                for i in range(len(run) - n + 1):
                    yield run[i : i + n]


class BM25:
    def __init__(self, rows):
        self.counts = [
            Counter(terms(f"{r['title']} {r['section']} {r['text']}")) for r in rows
        ]
        self.lengths = [max(1, c.total()) for c in self.counts]
        self.avg = sum(self.lengths) / len(rows) if rows else 1.0
        df = Counter(t for c in self.counts for t in c)
        self.idf = {
            t: log(1 + (len(rows) - f + 0.5) / (f + 0.5)) for t, f in df.items()
        }

    def scores(self, query):
        keys = sorted(set(terms(query)) & self.idf.keys())
        values = []
        for counts, length in zip(self.counts, self.lengths):
            norm = 1.2 * (0.25 + 0.75 * length / self.avg)
            values.append(
                sum(
                    self.idf[t] * 2.2 * counts[t] / (counts[t] + norm)
                    for t in keys
                    if t in counts
                )
            )
        return values


def ranks(scores, pool):
    """1-based rank among eligible chunks. Deterministic tie-break by chunk id."""
    return {
        i: n
        for n, i in enumerate(sorted(pool, key=scores.__getitem__, reverse=True), 1)
    }


def fuse(lexical, dense, pool):
    sparse_ranks = ranks(lexical, [i for i in pool if lexical[i] > 0])
    dense_ranks = ranks(dense, pool)
    hybrid = {
        i: 1 / (60 + dense_ranks[i])
        + (1 / (60 + sparse_ranks[i]) if i in sparse_ranks else 0)
        for i in pool
    }
    return hybrid, {
        "bm25": sparse_ranks,
        "dense": dense_ranks,
        "hybrid": ranks(hybrid, pool),
    }


def distinct(rows, order):
    seen = set()
    for i in order:
        doc_id = rows[i]["doc_id"]
        if doc_id not in seen:
            yield i
            seen.add(doc_id)


class Retriever:
    def __init__(self, *, cache=CACHE, chunking="heading"):
        from .neural import MODEL

        self.rows, self.vectors, self.model = read_index(cache, chunking)
        self.lexical = BM25(self.rows)
        self.ready = self.model == MODEL and all(self.vectors)

    def search(
        self,
        query,
        k=5,
        *,
        method="auto",
        topic=None,
        doc_ids=None,
        max_chars=2000,
        previous="",
    ):
        q = unicodedata.normalize("NFKC", query).lower().strip()[:500]
        if not q or k <= 0:
            return []
        if previous and len(q) < 15:
            q += " " + previous[-100:]
        pool = [
            i
            for i, r in enumerate(self.rows)
            if (not topic or topic == r["topic"])
            and (doc_ids is None or r["doc_id"] in doc_ids)
        ]
        if not pool:
            return []
        if method == "auto":
            method = os.getenv("CLIMBHUB_RAG_METHOD", "auto")
        if method == "auto":
            if self.ready:
                try:
                    return self._rank(q, k, "hybrid", pool, max_chars, guarded=True)
                except (ImportError, OSError, ValueError, RuntimeError):
                    # A local optional dependency or weight may be missing. Do
                    # not label sparse fallback as successful neural retrieval.
                    pass
            method = "lexical"
        return self._rank(q, k, method, pool, max_chars)

    def _rank(self, q, k, method, pool, max_chars, guarded=False):
        from .neural import similarity, rerank

        if method not in ("bm25", "lexical", "dense", "hybrid", "rerank", "rewrite"):
            raise ValueError(f"unknown retrieval method {method}")
        if method in ("lexical", "rewrite"):
            q = rewrite(q)
        if method != "dense":
            bm25 = self.lexical.scores(q)
        if method in ("bm25", "lexical"):
            scores = bm25
            ranking = ranks(scores, [i for i in pool if scores[i] > 0])
            positions = {"bm25": ranking}
        else:
            if not self.ready:
                raise RuntimeError(
                    "Run python -m assistant.rag models and build --neural first"
                )
            dense = similarity(self.vectors, q)
            if (
                guarded
                and max(bm25[i] for i in pool) == 0
                and max(dense[i] for i in pool) < 0.60
            ):
                return []
            if method == "dense":
                scores = dense
                ranking = ranks(scores, pool)
                positions = {"dense": ranking}
            else:
                scores, positions = fuse(bm25, dense, pool)
                ranking = positions["hybrid"]
                if method == "rerank":
                    candidates = list(distinct(self.rows, ranking))[:16]
                    scores = {
                        i: rerank(q, self.rows[i], bm25[i], dense[i])
                        for i in candidates
                    }
                    ranking = positions["rerank"] = ranks(scores, candidates)
        out = []
        for i in distinct(self.rows, ranking):
            row = self.rows[i]
            if len(row["text"]) > max_chars:
                continue
            out.append(
                dict(
                    row,
                    score=round(scores[i], 6),
                    method=method,
                    ranks={
                        name: order[i]
                        for name, order in positions.items()
                        if i in order
                    },
                )
            )
            max_chars -= len(row["text"])
            if len(out) >= min(50, k):
                break
        return out


@lru_cache(maxsize=2)
def current(snapshot):
    build()
    return Retriever()


def search(query: str, k: int = 5, **options) -> list[dict]:
    snapshot = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(DOCS.glob("*.md")))
    index = CACHE / "heading.db"
    key = (snapshot, index.stat().st_mtime_ns if index.exists() else None)
    return current(key).search(query, k, **options)
