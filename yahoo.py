"""Bounded Yahoo chart fetch shared by fetch.py and configure.py (Python 3 stdlib only)."""
import http.client, json, math, socket, threading, time, urllib.parse

URL = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=1m&range=1d"
MAX_BYTES = 2 * 1024 * 1024  # a 1m/1d chart is ~100 KB; anything near this is wrong
CHUNK = 64 * 1024


def price_points(result):
    """Usable minute closes, or Yahoo's timestamped last trade without history."""
    def valid(value):
        return type(value) in (float, int) and math.isfinite(value) and value > 0

    quotes = (result.get('indicators') or {}).get('quote') or [{}]
    closes = (quotes[0] or {}).get('close') or []
    points = [(t, c) for t, c in zip(result.get('timestamp') or [], closes)
              if valid(t) and valid(c)]
    if points:
        return points
    meta = result.get('meta') or {}
    t, price = meta.get('regularMarketTime'), meta.get('regularMarketPrice')
    return [(t, price)] if valid(t) and valid(price) else []


def _fetch(url, deadline, state, headers=None):
    parts = urllib.parse.urlsplit(url)
    cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    left = lambda: max(deadline - time.monotonic(), 0.001)
    # Connect (incl. TLS) can wait only for the time that remains.
    conn = state["conn"] = cls(parts.netloc, timeout=left())
    conn.request("GET", parts.path + "?" + parts.query, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    # Keep our own reference: http.client sets conn.sock = None inside getresponse()
    # when the server answers "Connection: close".
    sock = state["sock"] = conn.sock
    sock.settimeout(left())
    resp = conn.getresponse()  # headers
    if resp.status != 200:
        raise ValueError("HTTP %d" % resp.status)
    declared = resp.getheader("Content-Length")
    if declared and declared.isdigit() and int(declared) > MAX_BYTES:
        raise ValueError("response too large")
    buf = bytearray()
    while True:
        if resp.isclosed():  # body fully read; http.client already closed the socket
            break
        if time.monotonic() >= deadline:
            raise TimeoutError("response deadline exceeded")
        sock.settimeout(left())  # a read can wait only for what is left
        chunk = resp.read1(min(CHUNK, MAX_BYTES + 1 - len(buf)))
        if not chunk:
            break
        buf += chunk
        if len(buf) > MAX_BYTES:
            raise ValueError("response too large")
    return json.loads(bytes(buf))


def chart(sym, timeout=15):
    """Return the parsed chart `result[0]` for sym."""
    return get_json(URL % urllib.parse.quote(sym, safe=""), timeout=timeout)["chart"]["result"][0]


def get_json(url, headers=None, timeout=15):
    """GET url and return parsed JSON. Redirects are not followed, so keys stay with their host.

    `timeout` is an end-to-end deadline covering DNS, connect, TLS, headers and body.
    The request runs in a daemon thread. Connect, header and body reads are each
    limited to the time remaining; if something still blocks (e.g. DNS, which a
    socket timeout cannot interrupt) the caller gets TimeoutError at the deadline
    and the socket is shut down so the worker thread exits. The body is capped at
    MAX_BYTES. Raises on any violation.
    """
    deadline = time.monotonic() + timeout
    state, out = {"conn": None, "sock": None}, {}

    def run():
        try:
            out["value"] = _fetch(url, deadline, state, headers)
        except BaseException as e:
            out["error"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    conn = state["conn"]
    if t.is_alive():
        try:
            # Prefer our saved socket reference; conn.sock may be None or not yet set.
            sock = state["sock"] or (conn.sock if conn is not None else None)
            if sock is not None:
                sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        raise TimeoutError("request deadline exceeded")
    if conn is not None:
        conn.close()
    if "error" in out:
        raise out["error"]
    return out["value"]
