"""Optional keyed feeds (Alpaca, Finnhub), returned in Yahoo's chart shape. US stocks and ETFs only."""
import datetime, json, os, re, tempfile, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import yahoo

NAMES = {"yahoo": "Yahoo", "alpaca": "Alpaca", "finnhub": "Finnhub"}
KEY_FIELDS = {"alpaca": ("alpacaKeyId", "alpacaSecret"), "finnhub": ("finnhubKey",)}
US_SYMBOL = re.compile(r"[A-Z]{1,5}(-[AB])?")
EASTERN = ZoneInfo("America/New_York")


def keys_path():
    return os.path.expanduser("~/.config/omarchy/stock-ticker-keys.json")


def load_keys():
    try:
        with open(keys_path()) as f:
            keys = json.load(f)
        return keys if isinstance(keys, dict) else {}
    except (OSError, ValueError):
        return {}


def configured(name, keys):
    return name == "yahoo" or all(keys.get(field) for field in KEY_FIELDS[name])


def supports(name, sym):
    return name == "yahoo" or bool(US_SYMBOL.fullmatch(sym))


def us_session(now):
    """Today's regular session. Holidays have no trade after the open, so they stay grey."""
    day = datetime.datetime.fromtimestamp(now, EASTERN)
    if day.weekday() > 4:
        day -= datetime.timedelta(days=day.weekday() - 4)
    at = lambda h, m: int(day.replace(hour=h, minute=m, second=0, microsecond=0).timestamp())
    return {"regular": {"start": at(9, 30), "end": at(16, 0)}}


def stamp(text):
    return int(datetime.datetime.fromisoformat(text[:19] + "+00:00").timestamp())


def result(points, price, traded, previous, now, opened=None):
    return {"meta": {"regularMarketOpen": opened, "regularMarketPrice": price, "regularMarketTime": traded,
                     "previousClose": previous, "currentTradingPeriod": us_session(now)},
            "timestamp": [t for t, _ in points],
            "indicators": {"quote": [{"close": [c for _, c in points]}]}}


def alpaca(syms, keys, now):
    """Two or so requests cover the whole list. IEX prices: close to, not equal to, the full market."""
    headers = {"APCA-API-KEY-ID": keys["alpacaKeyId"], "APCA-API-SECRET-KEY": keys["alpacaSecret"]}
    wire = {s.replace("-", "."): s for s in syms}
    base = "https://data.alpaca.markets/v2/stocks/"
    query = {"symbols": ",".join(wire), "feed": "iex"}
    snaps = yahoo.get_json(base + "snapshots?" + urllib.parse.urlencode(query), headers)
    query.update(timeframe="1Min", limit=10000,
                 start=datetime.datetime.fromtimestamp(us_session(now)["regular"]["start"], EASTERN).isoformat())
    bars, token = {}, None
    for _ in range(5):
        page = yahoo.get_json(base + "bars?" + urllib.parse.urlencode(
            dict(query, page_token=token) if token else query), headers)
        for sym, rows in (page.get("bars") or {}).items():
            bars.setdefault(sym, []).extend((stamp(b["t"]), b["c"]) for b in rows)
        token = page.get("next_page_token")
        if not token:
            break
    out = {}
    for name, sym in wire.items():
        snap = snaps.get(name) or {}
        trade, daily, prior = snap.get("latestTrade"), snap.get("dailyBar"), snap.get("prevDailyBar")
        if trade and daily and prior:
            traded = stamp(trade["t"])
            # IEX sees a slice of the market: a thin name can sit silent there. Leave it to the next feed.
            session = us_session(now)["regular"]
            if session["start"] + 300 <= now < session["end"] and traded < now - 600:
                continue
            points = bars.get(name) or [(traded, trade["p"])]
            out[sym] = result(points, daily["c"], traded, prior["c"], now, daily.get("o"))
    return out


def finnhub(syms, keys, now, window):
    """One request per symbol (60/min free). No free minute bars, so samples are kept between polls."""
    path = os.path.expanduser("~/.cache/omarchy-stock-ticker/finnhub.json")
    try:
        with open(path) as f:
            history = json.load(f)
    except (OSError, ValueError):
        history = {}
    headers = {"X-Finnhub-Token": keys["finnhubKey"]}

    def one(sym):
        url = "https://finnhub.io/api/v1/quote?symbol=" + urllib.parse.quote(sym.replace("-", "."))
        try:
            return sym, yahoo.get_json(url, headers), None
        except Exception as e:
            return sym, None, e

    with ThreadPoolExecutor(8) as ex:
        replies = list(ex.map(one, syms))
    out = {}
    for sym, q, _ in replies:
        if not q or not q.get("t") or not q.get("c"):
            continue
        points = [p for p in history.get(sym, []) if p[0] >= now - max(window + 300, 3600)]
        if not points or q["t"] > points[-1][0]:
            points.append([q["t"], q["c"]])
        history[sym] = points
        out[sym] = result(points, q["c"], q["t"], q.get("pc"), now, q.get("o"))
    errors = [e for _, _, e in replies if e]
    if not out and errors:
        raise errors[0]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=os.path.dirname(path), delete=False) as f:
        json.dump(history, f)
    os.replace(f.name, path)
    return out


def reason(error):
    text = str(error)
    if text in ("HTTP 401", "HTTP 403"):
        return "rejected the key"
    return "rate limited" if text == "HTTP 429" else "unavailable"
