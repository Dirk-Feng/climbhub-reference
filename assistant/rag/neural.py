"""Optional, CPU-only BGE encoder. Downloads are explicit and hash-pinned."""

from __future__ import annotations

import json
import os
import tarfile
import tempfile
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

from .index import CACHE

MODEL = "Xenova/bge-small-zh-v1.5@75c43b0-int8-cls-l2-v1"
WEIGHTS = CACHE / "bge"
URL = (
    "https://registry.npmjs.org/@lemoncat7/dsh-companions-bge-small-zh/-/"
    "dsh-companions-bge-small-zh-1.0.0.tgz"
)
ARCHIVE_HASH = "a77016eba6803dfb64fbfbc8b7da5ef3156638a8464d4729e3d9156afde290c4"
HASHES = {
    "model.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
}
RANKER = Path(__file__).with_name("ranker.json")


def verified(path: Path, expected: str):
    if sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")


def install():
    """Explicit opt-in only. No npm scripts, extraction paths or remote code."""
    WEIGHTS.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=WEIGHTS) as work:
        archive = Path(work) / "bge.tar.gz"
        with urlopen(URL, timeout=90) as src:
            archive.write_bytes(src.read(30_000_000))
        verified(archive, ARCHIVE_HASH)
        files = [
            *HASHES,
            "model-manifest.json",
            "LICENSE",
            "LICENSE-APACHE-2.0",
            "NOTICE",
        ]
        with tarfile.open(archive, mode="r:gz") as package:
            for name in files:
                (Path(work) / name).write_bytes(
                    package.extractfile("package/" + name).read()
                )
        for name, expected in HASHES.items():
            verified(Path(work) / name, expected)
        for name in files:
            os.replace(Path(work) / name, WEIGHTS / name)
    return {"model": MODEL, "path": str(WEIGHTS), "sha256": HASHES}


def unit(v):
    import numpy as np

    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


class Encoder:
    def __init__(self):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        for name, expected in HASHES.items():
            verified(WEIGHTS / name, expected)
        self.tokens = Tokenizer.from_file(str(WEIGHTS / "tokenizer.json"))
        self.tokens.enable_truncation(max_length=384)
        self.tokens.no_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(WEIGHTS / "model.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )

    def states(self, query, passage=None):
        import numpy as np

        t = self.tokens.encode(query, passage)
        inputs = {
            "input_ids": t.ids,
            "attention_mask": t.attention_mask,
            "token_type_ids": t.type_ids,
        }
        hidden = self.session.run(
            ["last_hidden_state"],
            {k: np.asarray([v], dtype=np.int64) for k, v in inputs.items()},
        )[0][0]
        return hidden, t.sequence_ids

    def embed(self, texts):
        # Single-example inference keeps dynamic int8 ranges independent of
        # batch composition during incremental and full builds.
        return [unit(self.states(text)[0][0]).astype("<f4") for text in texts]

    def interactions(self, query, passage):
        """Pair encoding and token-level interaction features for the ranker."""
        import numpy as np

        hidden, ids = self.states(query, passage)
        q, d = [
            unit(hidden[[i for i, seg in enumerate(ids) if seg == s]]) for s in (0, 1)
        ]
        if not len(q) or not len(d):
            return 0.0, 0.0
        maxima = np.einsum("ij,kj->ik", q, d).max(axis=1)
        return float(maxima.mean()), float(maxima.min())


@lru_cache(maxsize=1)
def encoder():
    return Encoder()


def similarity(vectors, query):
    """Exact cosine search, no approximate index or separate network service."""
    import numpy as np

    matrix = np.stack([np.frombuffer(v, dtype="<f4", count=512) for v in vectors])
    q = encoder().embed(["为这个句子生成表示以用于检索相关文章：" + query])[0]
    return np.einsum("ij,j->i", matrix, q).tolist()


FEATURES = [
    "cosine",
    "bm25_log",
    "title_coverage",
    "body_coverage",
    "joint_mean_maxsim",
    "joint_min_maxsim",
]


def features(query, row, bm25, dense):
    from math import log1p

    from .index import document_text
    from .retrieve import terms

    keys = set(terms(query))
    coverage = [
        len(keys.intersection(terms(s))) / max(1, len(keys))
        for s in (row["title"], row["text"])
    ]
    joint = encoder().interactions(query, document_text(row))
    return [dense, log1p(bm25), *coverage, *joint]


@lru_cache(maxsize=1)
def coefficients():
    spec = json.loads(RANKER.read_text(encoding="utf-8"))
    if spec["features"] != FEATURES or spec["model"] != MODEL:
        raise ValueError("Reranker incompatible with encoder")
    return spec["coefficients"]


def rerank(query, row, bm25, dense):
    x = features(query, row, bm25, dense)
    return sum(a * b for a, b in zip(x, coefficients(), strict=True))
