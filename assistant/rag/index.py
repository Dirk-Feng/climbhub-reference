"""Versioned Markdown import. Only immutable passages leave this directory."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
DOCS = Path(__file__).with_name("docs")
CACHE = ROOT / ".run" / "rag"
SCHEMA_VERSION = "1"
CHUNKING = ("heading", "fixed")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def passages(path: Path, chunking: str):
    """Parse the documented Markdown subset strictly; retain section anchors."""
    if not re.fullmatch(r"[a-z0-9_-]{1,64}", path.stem):
        raise ValueError(f"{path.name} requires a stable lowercase id")
    raw = unicodedata.normalize("NFC", path.read_text(encoding="utf-8-sig")).strip()
    head, *parts = re.split(r"^##\s+", raw, flags=re.MULTILINE)
    heading, *fields = head.strip().splitlines()
    meta = {
        k.strip(): v.strip()
        for k, sep, v in (s.replace("：", ":", 1).partition(":") for s in fields)
        if sep
    }
    if not (
        heading.startswith("# ")
        and parts
        and all(meta.get(k) for k in ("来源", "版本", "分类"))
    ):
        raise ValueError(
            f"{path.name} missing title, sections, source, version or category"
        )
    sections = []
    for part in parts:
        section, _, body = part.strip().partition("\n")
        body = " ".join(body.split())
        if not section.strip() or not body:
            raise ValueError(f"{path.name} empty section {section}")
        sections.append((section.strip(), body))

    # Small sections are self-contained. Only split long sections. In the
    # fixed baseline windows may span sections, but never span two documents.
    groups = [sections] if chunking == "fixed" else [[s] for s in sections]
    width = 100 if chunking == "fixed" else 180
    for group in groups:
        full = ""
        offsets = []
        for name, body in group:
            if full:
                full += "\n"
            offsets.append((len(full), len(full) + len(body), name))
            full += body
        for start in range(0, len(full), width - 20):
            end = start + width
            anchor = " / ".join(n for a, b, n in offsets if a < end and b > start)
            text = full[start:end].strip()
            key = digest(f"{meta['版本']}|{anchor}|{text}")[:16]
            yield {
                "id": f"{path.stem}-{key}",
                "doc_id": path.stem,
                "title": heading[2:].strip(),
                "topic": meta["分类"],
                "section": anchor,
                "text": text,
                "source": meta["来源"],
                "version": meta["版本"],
            }
            if end >= len(full):
                break


def document_text(row):
    return f"{row['title']}。{row['section']}。{row['text']}"


def build(*, docs=DOCS, cache=CACHE, chunking="heading", neural=False, rebuild=False):
    """Replace the current corpus atomically, removing stale and duplicate chunks."""
    if chunking not in CHUNKING:
        raise ValueError("unknown chunking")
    if not docs.is_dir():
        raise FileNotFoundError(docs)
    start = perf_counter()
    cache.mkdir(exist_ok=True, parents=True)
    path = cache / f"{chunking}.db"
    rows = {}
    seen = set()
    skipped = 0
    for file in sorted(docs.glob("*.md")):
        for row in passages(file, chunking):
            key = digest(row["text"])
            if key in seen:
                skipped += 1
                continue
            seen.add(key)
            rows[row["id"]] = json.dumps(row, ensure_ascii=False)
    with closing(sqlite3.connect(path, timeout=60)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "CREATE TABLE IF NOT EXISTS chunks(id TEXT PRIMARY KEY, data TEXT, vector BLOB)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT)"
        )
        config = dict(db.execute("SELECT * FROM settings"))
        if rebuild or config.get("schema") != SCHEMA_VERSION:
            db.execute("DELETE FROM chunks")
            db.execute("DELETE FROM settings")
            db.execute("INSERT INTO settings VALUES ('schema', ?)", (SCHEMA_VERSION,))
        old = dict(db.execute("SELECT id, data FROM chunks"))
        deleted = old.keys() - rows.keys()
        changed = [(k, v) for k, v in rows.items() if old.get(k) != v]
        db.executemany("DELETE FROM chunks WHERE id=?", [(k,) for k in deleted])
        db.executemany("INSERT OR REPLACE INTO chunks(id, data) VALUES (?, ?)", changed)
        encoded = 0
        if neural:
            from .neural import MODEL, encoder

            if config.get("model") != MODEL:
                db.execute("UPDATE chunks SET vector=NULL")
            missing = list(
                db.execute(
                    "SELECT id, data FROM chunks WHERE vector IS NULL ORDER BY id"
                )
            )
            for offset in range(0, len(missing), 16):
                batch = missing[offset : offset + 16]
                embeddings = encoder().embed(
                    [document_text(json.loads(s)) for _, s in batch]
                )
                db.executemany(
                    "UPDATE chunks SET vector=? WHERE id=?",
                    [
                        (v.tobytes(), k)
                        for v, (k, _) in zip(embeddings, batch, strict=True)
                    ],
                )
            encoded = len(missing)
            db.execute("INSERT OR REPLACE INTO settings VALUES ('model', ?)", (MODEL,))
        model = dict(db.execute("SELECT * FROM settings")).get("model")
        count = db.execute("SELECT COUNT(vector) FROM chunks").fetchone()[0]
    return {
        "chunking": chunking,
        "docs": len({json.loads(s)["doc_id"] for s in rows.values()}),
        "chunks": len(rows),
        "duplicates": skipped,
        "upserted": len(changed),
        "removed": len(deleted),
        "encoded": encoded,
        "vectors": count,
        "model": model,
        "bytes": path.stat().st_size,
        "build_ms": round((perf_counter() - start) * 1000, 2),
        "fingerprint": digest("\n".join(rows.values())),
    }


def read_index(cache, chunking):
    with closing(sqlite3.connect(cache / f"{chunking}.db")) as db, db:
        db.execute("BEGIN")
        settings = dict(db.execute("SELECT * FROM settings"))
        data = list(db.execute("SELECT data, vector FROM chunks ORDER BY id"))
    return [json.loads(s) for s, _ in data], [v for _, v in data], settings.get("model")
