"""Explicit tools for local import, model install and evaluation."""

import argparse
import json
from pathlib import Path

from .index import CHUNKING, build
from .retrieve import search


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    b = sub.add_parser("build", help="sync markdown files with the index")
    b.add_argument("--neural", action="store_true")
    b.add_argument("--rebuild", action="store_true")
    b.add_argument("--chunking", choices=CHUNKING, default="heading")
    sub.add_parser("models", help="download and verify pinned BGE assets")
    q = sub.add_parser("query", help="inspect source passages and ranks")
    q.add_argument("query")
    q.add_argument("-k", type=int, default=5)
    q.add_argument("--method", default="auto")
    q.add_argument("--topic")
    q.add_argument("--previous", default="")
    e = sub.add_parser("evaluate", help="benchmark against frozen graded qrels")
    e.add_argument("--output", type=Path)
    e.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
    e.add_argument(
        "--lexical", action="store_true", help="only test BM25 and lexical rewrite"
    )
    options = vars(parser.parse_args())
    action = options.pop("action")
    try:
        if action == "evaluate":
            from .evaluate import run

            run(**options)
            return
        if action == "models":
            from .neural import install

            result = install()
        else:
            result = (build if action == "build" else search)(**options)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        parser.error(
            f"{error}\n神经检索需先安装 assistant/rag/requirements.txt 并执行 python -m assistant.rag models"
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
