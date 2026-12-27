"""No remote calls. Neural smoke tests require the explicitly installed assets."""

import hashlib
import importlib.util
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from .evaluate import aggregate, metrics
from .index import CACHE, DOCS, build, passages, read_index
from .neural import RANKER, WEIGHTS, verified
from .retrieve import Retriever, fuse


class LocalIndex(unittest.TestCase):
    def setUp(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = TemporaryDirectory(dir=CACHE)
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name)
        self.docs = self.cache / "docs"
        self.docs.mkdir()

    def put(self, name, text, version=1):
        path = self.docs / f"{name}.md"
        path.write_text(
            f"# 标题\n分类: 测试\n版本: {version}\n来源: 教案\n\n## 原理\n\n{text}\n",
            encoding="utf-8",
        )
        return path

    def test_incremental_replace_dedup_and_delete(self):
        self.put("alpha", "安静脚练习")
        self.put("duplicate", "安静脚练习")
        self.put("beta", "缓板重心转移")

        def sync():
            return build(cache=self.cache, docs=self.docs)

        before = sync()
        self.assertEqual(before["duplicates"], 1)
        self.assertEqual(before["chunks"], 2)
        self.assertEqual(sync()["upserted"], 0)
        (self.docs / "duplicate.md").unlink()
        self.put("alpha", "练习新的旗式动作", version=2)
        change = sync()
        self.assertEqual((change["upserted"], change["removed"]), (1, 1))
        reader = Retriever(cache=self.cache)
        self.assertEqual(reader.search("安静脚", method="bm25"), [])
        self.assertEqual(reader.search("旗式", method="bm25")[0]["version"], "2")
        (self.docs / "alpha.md").unlink()
        self.assertEqual(sync()["removed"], 1)
        self.assertEqual(
            [r["doc_id"] for r in Retriever(cache=self.cache).rows], ["beta"]
        )
        self.assertEqual(
            sync()["fingerprint"],
            build(cache=self.cache, docs=self.docs, rebuild=True)["fingerprint"],
        )

    def test_malformed_document_keeps_previous_index(self):
        item = self.put("notes", "重心移动")
        build(cache=self.cache, docs=self.docs)
        item.write_text("# 缺少来源\n## 章节\n不发布", encoding="utf-8")
        with self.assertRaises(ValueError):
            build(cache=self.cache, docs=self.docs, rebuild=True)
        self.assertEqual(Retriever(cache=self.cache).rows[0]["text"], "重心移动")
        with self.assertRaises(ValueError):
            verified(item, "0" * 64)

    def test_chunk_overlap_and_section_boundaries(self):
        item = self.put("notes", "".join(chr(0x4E00 + i) for i in range(230)))
        item.write_text(
            item.read_text(encoding="utf-8") + "\n## 应用\n继续下一节\n",
            encoding="utf-8",
        )
        sections = list(passages(item, "heading"))
        self.assertEqual(sections[0]["text"][-20:], sections[1]["text"][:20])
        self.assertEqual(sections[-1]["section"], "应用")
        self.assertTrue(any(" / " in s["section"] for s in passages(item, "fixed")))

    def test_citations_filters_context_and_missing_query(self):
        report = build(cache=self.cache)
        self.assertGreaterEqual(report["docs"], 48)
        self.assertGreaterEqual(report["chunks"], 200)
        r = Retriever(cache=self.cache)
        for section in ("第一阶段练精准", "第二阶段练平衡", "第三阶段检验迁移"):
            found = r.search(
                section, doc_ids=["drill"], section=section, method="lexical"
            )
            self.assertEqual([h["section"] for h in found], [section])
        self.assertFalse(r.search("脚法", section="已删除章节", method="lexical"))
        hits = r.search("脚法", topic="脚法", method="lexical")
        self.assertTrue(hits)
        self.assertEqual(len(hits), len({h["doc_id"] for h in hits}))
        for h in hits:
            self.assertEqual(h["topic"], "脚法")
            self.assertIn(
                h["text"], (DOCS / (h["doc_id"] + ".md")).read_text(encoding="utf-8")
            )
        self.assertEqual(r.search("如何切西瓜", method="lexical"), [])
        self.assertEqual(r.search("脚法", doc_ids=[], method="lexical"), [])
        self.assertEqual(r.search("脚法", max_chars=2, method="lexical"), [])
        self.assertEqual(
            r.search("还有呢", previous="sloper", method="lexical")[0]["doc_id"],
            "sloper",
        )
        with self.assertRaises(RuntimeError):
            r.search("移重", method="dense")
        with patch.dict("os.environ", {"CLIMBHUB_RAG_METHOD": "auto"}):
            self.assertEqual(r.search("静态平衡")[0]["method"], "lexical")

    @unittest.skipUnless(
        (WEIGHTS / "model.onnx").is_file()
        and all(
            importlib.util.find_spec(p) for p in ("numpy", "tokenizers", "onnxruntime")
        ),
        "run python -m assistant.rag models after installing neural extras",
    )
    def test_semantic_index_and_cold_rebuild_are_equivalent(self):
        self.put("hold", "小脚点轻放，逐渐把重心转到支撑脚。")
        self.put("warm", "先热身。")
        self.assertEqual(
            build(cache=self.cache, docs=self.docs, neural=True)["encoded"], 2
        )
        self.put("warm", "先活动全身并热身。", version=2)
        self.assertEqual(
            build(cache=self.cache, docs=self.docs, neural=True)["encoded"], 1
        )
        args = (self.cache, "heading")
        first = read_index(*args)
        self.assertTrue(all(len(v) == 512 * 4 for v in first[1]))
        build(cache=self.cache, docs=self.docs, neural=True, rebuild=True)
        self.assertEqual(first, read_index(*args))
        r = Retriever(cache=self.cache)
        for method in ("dense", "hybrid", "rerank", "rewrite"):
            h = r.search("小脚点", k=1, method=method)[0]
            self.assertEqual(h["doc_id"], "hold")
            self.assertIn("dense", h["ranks"])
        with (
            patch.dict("os.environ", {"CLIMBHUB_RAG_METHOD": "auto"}),
            patch(
                f"{__package__}.neural.similarity",
                side_effect=ImportError("unavailable"),
            ),
        ):
            self.assertEqual(r.search("小脚点")[0]["method"], "lexical")


class Judgments(unittest.TestCase):
    def test_metrics_rrf_and_missing_labels(self):
        qrels = {"a": 2, "b": 1, "c": 2}
        scores = metrics(qrels, ["b", "c"])
        self.assertEqual((scores["recall5"], scores["mrr10"]), (0.5, 0.5))
        self.assertGreater(scores["ndcg10"], 0)
        self.assertLess(scores["ndcg10"], 1)
        self.assertEqual(metrics(qrels, ["a", "c", "b"])["ndcg10"], 1)
        with self.assertRaises(ValueError):
            metrics(qrels, ["a", "a"])
        with self.assertRaises(ValueError):
            metrics({"a": 1}, [])
        self.assertEqual(
            aggregate([dict(scores, ms=i) for i in range(1, 21)])["p95_ms"], 19
        )
        values, positions = fuse([0.0, 1.2], [0.7, 0.6], [0, 1])
        self.assertEqual(positions["hybrid"][1], 1)
        self.assertAlmostEqual(values[1], 1 / 61 + 1 / 62)

    def test_training_prompts_pinned(self):
        expected = json.loads(RANKER.read_text(encoding="utf-8"))
        data = Path(__file__).with_name("training.tsv").read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), expected["training_sha256"])
        self.assertEqual(expected["pairs"], 480)
