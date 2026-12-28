"""Chinese lexical retrieval; one passage per source document."""

import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from math import log

from .index import CACHE, DOCS, build, read_index

ALIASES = {
    "小脚点": ("脚尖站不住", "微小脚点", "不敢踩", "小点踩", "豆子点"),
    "安静脚": ("脚法", "踢墙", "静音脚", "脚步声", "无声脚"),
    "重心转移": ("移重", "移髋", "重心移动"),
    "静态平衡": ("站不稳", "三点支撑", "静力平衡"),
    "缓板": ("slab", "正板", "斜板"),
    "直墙": ("垂壁", "垂直墙"),
    "仰角": ("负角", "overhang", "倒板", "反斜", "屋檐"),
    "旗式": ("flagging", "旗杆", "旗帜", "插旗"),
    "开门": ("barn door", "摆出去"),
    "圆包": ("sloper", "馒头点", "圆滚滚", "圆滑的手点"),
    "捏点": ("pinch", "捏握"),
    "小边": ("crimp", "扣点"),
    "勾脚跟": ("heel hook", "挂脚跟", "钩脚跟", "脚后跟"),
    "勾脚尖": ("toe hook", "钩脚尖", "脚背"),
    "摩擦踩点": ("蹭墙", "抹墙", "smear"),
    "动态": ("dyno", "跳抓"),
    "读线": ("读图", "预读", "看线路"),
    "换线": ("定线", "改线"),
    "恢复": ("休整", "休息日"),
    "攀岩鞋": ("岩鞋", "鞋码"),
    "抱石": ("bouldering",),
    "屏息": ("憋气", "屏气"),
    "热身": ("暖身", "开爬前", "热起来"),
    "体积点": ("几何块", "多面体", "volume"),
    "视频": ("录像", "回放"),
    "横移": ("横着走", "横着爬"),
    "训练日志": ("练习记录", "训练记录", "训练日记"),
    "内刃": ("鞋内侧", "鞋的内侧"),
    "外刃": ("鞋外侧", "鞋的外侧"),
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


# A compact climbing lexicon complements character n-grams. Treat
# whole-domain matches as distinct terms, never as direct document selectors.
_TERMS = """
开手 扣握 攀岩鞋 岩鞋 鞋码 换脚 送髋 侧身 直臂 高抬脚 呼吸 重心
移重 平衡 死点 摆荡 复盘 训练课 指力 张力 精准 脚法 指腹 起步
完攀 保护器 先锋 顶绳 下攀 垫子 落地垫 耐力 攀登者 脚跟 脚尖 脚底
手腕 拇指 手汗 甩手 镁粉 排队 票卡 余次 次卡 时间卡 预算 换线
墙区 到馆 门店 选馆 适用门店 训练强度 配重 初学 新手 初次 首次 进步
害怕 恐高 紧张 恢复 高度 休息点 低位 横向 掉脚 控制 手臂 步幅
手指 受伤 疼痛 疲劳 肘部 屈臂 耐力 抱石等级 激活
"""
DOMAIN = tuple(dict.fromkeys([*ALIASES, *_TERMS.split()]))
QUESTION_WORDS = re.compile(
    "如何|怎么|为什么|什么|怎样|是否|时候|可以|应该|有用|一个|合适|哪个|哪些|还有|没有|"
    "需要|一下|自己|已经|一直|一点|一起|一只|一条|因为|容易|每次|同一|适合|能否|要不要|太多|"
    "[的不总也了我他是很在上常要会能这那吗呢呀啊只颗块]"
)


def terms(text):
    # Character bigrams keep unseen Chinese compounds searchable. Avoid the
    # spurious overlap caused by single function words in unrelated questions.
    for term in DOMAIN:
        for _ in range(text.count(term)):
            yield "@" + term
    text = QUESTION_WORDS.sub(" ", text)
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
            Counter(terms(f"{r['title']} {r['section']} {r['section']} {r['text']}"))
            for r in rows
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
        section=None,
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
            and (section is None or section == r["section"])
            and (doc_ids is None or r["doc_id"] in doc_ids)
        ]
        if doc_ids and section is None:
            # A skill may name a particular chapter inside a known document.
            # Preserve exact anchors before semantic ranking on similar labels.
            anchors = [i for i in pool if self.rows[i]["section"] in q]
            pool = anchors or pool
        if not pool:
            return []
        if method == "auto":
            method = os.getenv("CLIMBHUB_RAG_METHOD", "auto")
        if method == "auto":
            if self.ready:
                try:
                    return self._rank(q, k, "rewrite", pool, max_chars, guarded=True)
                except (ImportError, OSError, ValueError, RuntimeError):
                    # A local optional dependency or weight may be missing. Do
                    # not label sparse fallback as successful neural retrieval.
                    pass
            method = "lexical"
        return self._rank(q, k, method, pool, max_chars)

    def _rank(self, q, k, method, pool, max_chars, guarded=False):
        from .neural import rerank, similarity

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
