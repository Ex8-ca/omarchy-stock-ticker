#!/usr/bin/env python3
"""Print {"active": bool, "quotes": [{s, p, d5, pct5, pctw, alert}]}. Per symbol: price, move over the last 5 minutes,
and the move over the alert window (default 15 min) with alert=true when |pctw| >= threshold (default 5%).

Feed: Yahoo Finance's public 1-minute chart endpoint (no API key, unofficial, may change).
Config (optional): ~/.config/omarchy/stock-ticker.json
  {"symbols": ["AAPL", ...], "alertPercent": 5, "alertWindowMinutes": 15,
   "schedule": {"start": "06:00", "end": "17:00", "days": ["mon", "tue", "wed", "thu", "fri"]}}
Schedule (optional, local time): outside it, active=false and no requests are made. Omit for always on.
"""
import datetime, json, os
from concurrent.futures import ThreadPoolExecutor

import yahoo

DEFAULT = ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "AMD", "NFLX",
           "JPM", "V", "WMT", "COST", "XOM", "SPY", "QQQ"]

def config():
    try:
        with open(os.path.expanduser("~/.config/omarchy/stock-ticker.json")) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except Exception:
        return {}

def number(v, default):
    try:
        v = float(v)
        return v if v > 0 else default
    except (TypeError, ValueError):
        return default

CFG = config()
ALERT_PCT = number(CFG.get("alertPercent"), 5.0)
ALERT_WIN = number(CFG.get("alertWindowMinutes"), 15.0) * 60

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

def minutes(v, default):
    try:
        h, m = str(v).split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return default

def active(now=None):
    sch = CFG.get("schedule")
    if not isinstance(sch, dict):
        return True
    now = now or datetime.datetime.now()
    days = sch.get("days")
    days = [str(d).lower()[:3] for d in days] if isinstance(days, list) else DAYS
    if DAYS[now.weekday()] not in days:
        return False
    start, end = minutes(sch.get("start"), 0), minutes(sch.get("end"), 24 * 60)
    cur = now.hour * 60 + now.minute
    # start > end means an overnight window (e.g. 18:00-02:00)
    return start <= cur < end if start <= end else (cur >= start or cur < end)

def symbols():
    s = CFG.get("symbols")
    if isinstance(s, list) and s:
        return [str(x).upper() for x in s][:100]
    return DEFAULT

def quote(sym):
    try:
        r = yahoo.chart(sym, timeout=15)
        pts = yahoo.price_points(r)
        if not pts:
            return None
        last_t, last = pts[-1]
        # Use the minute covering the target, never a trade from hours earlier.
        # Round away chart float noise before comparing fractional-cent moves.
        digits = 4 if last < 1 or r.get('meta', {}).get('priceHint') == 4 else 2
        price = round(last, digits)

        def move(seconds):
            target = last_t - seconds
            ref = next((c for t, c in reversed(pts) if target - 60 < t <= target), None)
            if ref is None:
                return None, None
            ref = round(ref, digits)
            if not ref:
                return None, None
            delta = round(price - ref, digits)
            return delta, delta / ref * 100

        d, pct5 = move(300)
        _, pctw = move(ALERT_WIN)
        return {"s": sym, "p": price, "asOf": last_t, "d5": d,
                "pct5": round(pct5, 3) if pct5 is not None else None,
                "pctw": round(pctw, 3) if pctw is not None else None,
                "win": round(ALERT_WIN / 60), "alert": pctw is not None and abs(pctw) >= ALERT_PCT}
    except Exception:
        return None

if not active():
    print(json.dumps({"active": False, "quotes": []}))
else:
    with ThreadPoolExecutor(8) as ex:
        print(json.dumps({"active": True, "quotes": [q for q in ex.map(quote, symbols()) if q]}))
