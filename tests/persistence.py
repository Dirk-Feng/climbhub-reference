"""Check committed business rows across a complete project stop/start, without exporting their contents."""
import hashlib
import json
import os
from pathlib import Path
import sys

from common import db


def snapshot():
    keys = {
        "members": "id", "orders": "id", "cards": "id", "card_scope": "card_id,shop_id",
        "visits": "id", "reversals": "visit_id", "reviews": "id", "campaigns": "id",
        "sale_events": "id", "event_receipts": "event_id", "notices": "id",
        "daily_sales": "shop_id,sales_day", "redemption_attempts": "operator_id,request_id",
    }
    assert db("SELECT COUNT(*) FROM sale_events WHERE status <> 'DONE'") == "0"
    # 主键顺序固定，排除可过期会话和服务启动时自然变化的运行指标。
    sql = "START TRANSACTION WITH CONSISTENT SNAPSHOT;\n" + "\n".join(
        f"SELECT '{table}', t.*" + (", t.member_id" if table=="visits" else "") + f" FROM {table} t ORDER BY {order};" for table, order in keys.items()
    ) + "\nCOMMIT;"
    rows = {table: [] for table in keys}
    for line in db(sql).splitlines():
        name, row = line.split("\t", 1)
        rows[name].append(row)
    assert rows["orders"] and rows["event_receipts"]
    return {k: dict(count=len(v), sha256=hashlib.sha256("\n".join(v).encode()).hexdigest())
            for k, v in rows.items()}


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in (["before"], ["after"]):
        raise SystemExit("python3 tests/persistence.py before|after (assertions required)")
    path = Path(os.getenv("CH_ACCEPTANCE_DIR", Path(__file__).resolve().parents[1] / ".run")) / "persistence.json"
    actual = snapshot()
    if sys.argv[1] == "before":
        path.write_text(json.dumps(actual, indent=2) + "\n")
    else:
        expected = json.loads(path.read_text())
        assert expected == actual, [k for k in actual if actual[k] != expected.get(k)]
        print("PASS full stop/start, ordered MySQL rows identical", {k: v["count"] for k, v in actual.items()})
