"""One attempt only. Never retain request/response content, identity, URL, or exception text."""
from http.client import HTTPConnection, HTTPException, IncompleteRead
import json
import re
import time
from uuid import UUID, uuid4


def outcome(code, result):
    if code == 200:
        return 'replay' if result['replay'] else 'issued'
    if code == 409 and result.get('message') == '已售罄':
        return 'sold_out'
    if code == 409 and '限购' in result.get('message', ''):
        return 'quota'
    if code == 429:
        return 'throttled'
    if code == 503:
        return 'unavailable'
    return 'system_error' if code >= 500 else 'other_rejection'


def identifier(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None


def request(port, path, token, body=None, *, record=None, kind=None, phase=None, workers=None):
    """Keep the historical tuple for callers. The supplied record is complete even on transport errors."""
    assert port in (18740, 18744, 18749)
    sale = path == '/pay' or path.endswith('/buy')
    write = sale or path.endswith(('/verify', '/reverse', '/verify/cancel'))
    row = record if record is not None else {}
    client = str(uuid4())
    row.update(client=client, kind=kind or ('purchase' if sale else 'api'), retries=0,
               phase=phase, workers=workers, http=0, instance=0, trace=None, bytes=0, timings={},
               result='client_error', unknown=write, error=None)
    headers = {'Content-Type': 'application/json', 'X-Lab-Id': client}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = json.dumps(body).encode() if body is not None else None
    conn = HTTPConnection('127.0.0.1', port, timeout=30)
    row['startUs'] = time.time_ns() // 1000
    start = time.monotonic_ns()

    def elapsed():
        return round((time.monotonic_ns()-start)/1e6, 3)

    try:
        conn.request('POST' if data else 'GET', '/api' + path, body=data, headers=headers)
        row['sentMs'] = elapsed()
        response = conn.getresponse()
        status = row['http'] = response.status
        row['headersMs'] = elapsed()
        node = response.getheader('X-Instance', '')
        if node in ('18740', '18744'):
            row['instance'] = int(node)
        upstream = response.getheader('X-Upstream-Ms','')
        if re.fullmatch(r'[0-9]{1,9}(?:\.[0-9]{1,12})?',upstream):
            row['upstreamMs'] = float(upstream)
        row['trace'] = identifier(response.getheader('X-Request-Id', ''))
        for name, duration in re.findall(r'([a-z]{1,24});dur=([0-9.]{1,18})', response.getheader('Server-Timing', '')):
            if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', duration):
                row['timings'][name] = float(duration)
        if status != 200:
            row['result'] = outcome(status, {})
            row['unknown'] = write and (status >= 500 or status == 408)
        raw = response.read()
        row['bytes'] = len(raw)
        try:
            result = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError) as exc:
            row['error'] = type(exc).__name__ if raw else 'EmptyBody'
            if status == 200:
                raise
            result = {}
        if status == 200:
            if not row['instance']:
                row['error'] = 'MissingInstance'
                raise ValueError('missing service identity')
            if sale:
                if type(result['replay']) is not bool or type(result['card']['orderId']) is not int:
                    raise ValueError('invalid receipt')
                row['result'] = outcome(status, result)
            elif path == '/chat' and result['trace']['status'] != 'ok':
                reason = result['trace']['status']
                row['result'] = 'assistant_' + (reason if reason in ('timeout','unavailable','clarify','error') else 'degraded')
            elif kind == 'board' and result['partial']:
                row['result'] = 'partial'
            else:
                row['result'] = 'ok'
            row['unknown'] = False
        else:
            row['result'] = outcome(status, result if isinstance(result,dict) else {})
        return row['instance'], status, result
    except (OSError, HTTPException, KeyError, ValueError, TypeError) as exc:
        if isinstance(exc, IncompleteRead):
            row['bytes'] = len(exc.partial)
        row['error'] = row['error'] or type(exc).__name__
        raise
    finally:
        row['ms'] = elapsed()
        row['endUs'] = time.time_ns() // 1000
        conn.close()
