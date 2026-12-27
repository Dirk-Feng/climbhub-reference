"""Network boundary. Only GETs to this project's local Java API can carry a grant."""
from concurrent.futures import Future, TimeoutError as FutureTimeout
from http.client import HTTPException
import json
import re
from threading import BoundedSemaphore, Thread
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "http://127.0.0.1:18740/api/"
MAX_BYTES = 128 * 1024
_IO_SLOTS = BoundedSemaphore(16)


class Failure(Exception):
    """A short safe category, never an upstream URL, credential, payload or error string."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Failure("redirect")


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def fetch(request, deadline, *, local=False):
    # urllib's socket timeout covers inactivity, not a whole slow stream or DNS resolution.
    # A late worker retains its slot until it really exits. Never queue unbounded background I/O.
    if deadline <= monotonic():
        raise Failure("timeout")
    if not _IO_SLOTS.acquire(blocking=False):
        raise Failure("busy")
    future = Future()

    def run():
        try:
            future.set_result(_receive(request, deadline, local))
        except Exception as error:
            future.set_exception(error)
        finally:
            _IO_SLOTS.release()

    try:
        Thread(target=run, daemon=True).start()
    except RuntimeError:
        _IO_SLOTS.release()
        raise Failure("busy") from None
    try:
        return future.result(timeout=max(0, deadline - monotonic()))
    except FutureTimeout:
        raise Failure("timeout") from None


def _receive(request, deadline, local):
    left = deadline - monotonic()
    if left <= 0:
        raise Failure("timeout")
    try:
        # Do not let a system-wide HTTP proxy receive a loopback capability.
        opener = build_opener(NoRedirect, ProxyHandler({})) if local else build_opener(NoRedirect)
        with opener.open(request, timeout=left) as response:
            raw = bytearray()
            while block := response.read1(min(16384, MAX_BYTES + 1 - len(raw))):
                raw.extend(block)
                if len(raw) > MAX_BYTES:
                    raise Failure("too_large")
                if monotonic() > deadline:
                    raise Failure("timeout")
        return json.loads(raw)
    except HTTPError as error:
        raise Failure("denied" if error.code in (401, 403) else "http_error") from None
    except TimeoutError:
        raise Failure("timeout") from None
    except URLError as error:
        raise Failure("timeout" if isinstance(error.reason, TimeoutError) else "offline") from None
    except (ValueError, OSError, HTTPException, RecursionError):
        raise Failure("bad_data") from None


class Java:
    def __init__(self, grant=None):
        self._grant = grant

    def get(self, path, params=None, *, deadline):
        headers = {"Accept": "application/json"}
        if path == "guide/cards":
            if not self._grant:
                raise Failure("denied")
            headers["Authorization"] = "Bearer " + self._grant
        elif not re.fullmatch(r"public/(?:clock|shops(?:/\d+)?)|shops/\d+/reviews", path):
            raise Failure("denied")
        url = BASE + path + ("?" + urlencode(params) if params else "")
        return fetch(Request(url, headers=headers), min(deadline, monotonic() + 2), local=True)
