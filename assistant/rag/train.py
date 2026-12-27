"""Train a regularized pairwise ranker on *only* the dedicated technical prompts."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from .index import CACHE, build
from .neural import FEATURES, MODEL, features, similarity
from .retrieve import Retriever, distinct, fuse

TRAIN = Path(__file__).with_name("training.tsv")


def differences(retriever):
    """Mine top unrelated documents using the same retrieval logic as inference."""
    pool = range(len(retriever.rows))
    for line in TRAIN.read_text(encoding="utf-8").splitlines():
        label, *questions = line.split("\t")
        for q in questions:
            q = q.lower()
            lexical = retriever.lexical.scores(q)
            dense = similarity(retriever.vectors, q)
            _, positions = fuse(lexical, dense, pool)
            docs = list(distinct(retriever.rows, positions["hybrid"]))
            positive = next(i for i in docs if retriever.rows[i]["doc_id"] == label)
            candidates = [i for i in docs if i != positive][:5]

            def row(i, q=q, lexical=lexical, dense=dense):
                return np.array(features(q, retriever.rows[i], lexical[i], dense[i]))

            pos = row(positive)
            for negative in candidates:
                yield pos - row(negative)


def fit(*, cache=CACHE):
    """Minimize sum(log(1 + exp(-w·(x+ - x-)))) + 5||w||² via Newton steps."""
    report = build(cache=cache, neural=True)
    delta = np.stack(list(differences(Retriever(cache=cache))))
    scale = np.maximum(1e-6, delta.std(axis=0))
    x = delta / scale
    w = np.zeros(len(FEATURES))
    for _ in range(20):
        p = 1.0 / (1 + np.exp(np.clip(x @ w, -50, 50)))
        grad = 10 * w - x.T @ p
        hessian = 10 * np.eye(len(w)) + x.T @ ((p * (1 - p))[:, None] * x)
        w -= np.linalg.solve(hessian, grad)
    return {
        "model": MODEL,
        "features": FEATURES,
        "coefficients": (w / scale).round(8).tolist(),
        "pairs": len(x),
        "training_sha256": sha256(TRAIN.read_bytes()).hexdigest(),
        "corpus_sha256": report["fingerprint"],
    }


if __name__ == "__main__":
    print(json.dumps(fit(), indent=2))
