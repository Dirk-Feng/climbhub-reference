"""Run only on the loopback interface behind the project's Java session boundary."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys

from .guide import chat
from .model import Live, Offline, configured
from .transport import encode


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # Don't record paths, client identities, requests or credentials.

    def _send(self, code, body):
        data = encode(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json;charset=UTF-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            return self._send(200, {"ok": True, "mode": configured().mode})
        self._send(404, {})

    def do_POST(self):
        if self.path != "/chat":
            return self._send(404, {})
        try:
            self.connection.settimeout(3)
            size = int(self.headers["Content-Length"])
            if size < 1 or size > 16384 or self.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(self.rfile.read(size))
            if type(data) is not dict or set(data) - {"message", "history", "grant"}:
                raise ValueError
            history = data.get("history", [])
            if type(history) is not list or len(history) > 6:
                raise ValueError
            if not all(type(m) is str and 0 < len(m.strip()) <= 500 for m in [*history, data["message"]]):
                raise ValueError
            grant = data.get("grant")
            if grant is not None and (not isinstance(grant, str) or not grant.isascii() or
                                      not grant.isprintable() or len(grant) > 512):
                raise ValueError
        except (TypeError, ValueError, KeyError, TimeoutError, RecursionError):
            return self._send(400, {"message": "请只传入有效的消息和上下文"})
        result = chat(**data)
        print(encode({"mode": result["mode"], **result["trace"]}), flush=True)
        self._send(200, result)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        ThreadingHTTPServer(("127.0.0.1", 18741), Handler).serve_forever()
    elif sys.argv[1:] in (["smoke"], ["live"]):
        policy = Live() if sys.argv[1] == "live" else Offline()
        result = chat("我在杭州，抱石 V3，明天下午想练静态平衡，预算 100 元以内，最近换过线更好。只推荐一家。",
                      model=policy)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result["shopId"] and result["trace"]["status"] == "ok" else 1)
    else:
        sys.exit("Usage: python3 -m assistant [smoke|live]")
