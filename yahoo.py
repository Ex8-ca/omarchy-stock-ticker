"""Bounded Yahoo chart fetch shared by fetch.py and configure.py (Python 3 stdlib only)."""
import json, time, urllib.parse, urllib.request

MAX_BYTES = 2 * 1024 * 1024  # a 1m/1d chart is ~100 KB; anything near this is wrong
CHUNK = 64 * 1024


def chart(sym, timeout=15):
    """Return the parsed chart `result[0]` for sym.

    `timeout` is a TOTAL deadline (connect + headers + body), not a per-socket-read
    timeout, and the body is capped at MAX_BYTES. Raises on any violation.
    """
    deadline = time.monotonic() + timeout
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=1m&range=1d" % urllib.parse.quote(sym, safe="")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        declared = resp.headers.get("Content-Length")
        if declared and declared.isdigit() and int(declared) > MAX_BYTES:
            raise ValueError("response too large")
        buf = bytearray()
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError("response deadline exceeded")
            # read1 returns after one socket read; read(n) would block until n bytes
            # arrive, letting a slow drip hold the worker past the deadline.
            chunk = resp.read1(min(CHUNK, MAX_BYTES + 1 - len(buf)))
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_BYTES:
                raise ValueError("response too large")
    return json.loads(bytes(buf))["chart"]["result"][0]
