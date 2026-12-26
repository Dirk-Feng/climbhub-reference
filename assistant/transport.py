"""Network boundary. Only GETs to this project's local Java API can carry a grant."""
from http.client import HTTPException
import json
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "http://127.0.0.1:18740/api/"
MAX_BYTES = 128 * 1024


class Failure(Exception):
    """A short safe category, never an upstream URL, credential, payload or error string."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise Failure("redirect")


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def fetch(request, deadline, *, local=False):
    left = deadline - monotonic()
    if left <= 0:
        raise Failure("timeout")
    try:
        # Do not let a system-wide HTTP proxy receive a loopback capability.
        opener = build_opener(NoRedirect, ProxyHandler({})) if local else build_opener(NoRedirect)
        with opener.open(request, timeout=left) as response:
            raw = response.read(MAX_BYTES + 1)
        if monotonic() > deadline:
            raise Failure("timeout")
        if len(raw) > MAX_BYTES:
            raise Failure("too_large")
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
