#!/usr/bin/env python3
"""Print {"active": bool, "quotes": [{s, p, d5, pct5, pctw, alert}]}. Also "failed" symbols and
the "feedDown"/"stale" health flags. Per symbol: price, move over the last 5 minutes,
and the move over the alert window (default 15 min) with alert=true when |pctw| >= threshold (default 5%).

Feeds: Yahoo Finance (default, no key, unofficial), optionally Alpaca or Finnhub with your own key.
Only the selected feed is used,
unless "useBackups" is on.
Config (optional): ~/.config/omarchy/stock-ticker.json
  {"symbols": ["AAPL", ...], "alertPercent": 5, "alertWindowMinutes": 15,
   "schedule": {"start": "06:00", "end": "17:00", "days": ["mon", "tue", "wed", "thu", "fri"]}}
Schedule (optional, local time): outside it, active=false and no requests are made. Omit for always on.
"""
import datetime, json, os, time
from concurrent.futures import ThreadPoolExecutor

import providers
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

QUIET_AFTER = 10 * 60  # open market but no trade this long: greyed on the strip
STALE_AFTER = 20 * 60  # covers Yahoo's usual 15-minute exchange delay

def market_open(meta, last_t, now):
    """True during today's regular session, once it has produced a trade.

    Unknown session times count as open, so a feed change never greys everything.
    """
    period = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
    start, end = period.get('start'), period.get('end')
    if not start or not end:
        return True
    return start <= now < end and last_t >= start

def opening_price(r, opened):
    """Open of today's first minute bar."""
    bars = ((r.get('indicators') or {}).get('quote') or [{}])[0] or {}
    return next((o for t, o in zip(r.get('timestamp') or [], bars.get('open') or []) if o and t >= opened), None)

# Extra polls just after an open; late symbols are picked up by the second and third.
AFTER_OPEN = (5, 20, 40)

def wake_at(sessions, now):
    """Next just-after-open poll due within the hour, or None."""
    due = [start + s for start, _, _ in sessions.values() if start for s in AFTER_OPEN]
    return min((t for t in due if now < t <= now + 3600), default=None)

def quote(sym, errors=None, sessions=None, chart=None):
    try:
        r = chart if chart is not None else yahoo.chart(sym, timeout=15)
        pts = yahoo.price_points(r)
        if not pts:
            raise ValueError("no price data")
        last_t, last = pts[-1]
        if sessions is not None:
            period = ((r.get('meta') or {}).get('currentTradingPeriod') or {}).get('regular') or {}
            sessions[sym] = (period.get('start'), period.get('end'), last_t)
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

        meta = r.get('meta') or {}
        live = market_open(meta, last_t, time.time())
        d, pct5 = move(300)
        _, pctw = move(ALERT_WIN)
        # In the first five minutes there is nothing 5 minutes old: measure from the opening price.
        opened = ((meta.get('currentTradingPeriod') or {}).get('regular') or {}).get('start')
        if live and d is None and opened and last_t - 300 < opened:
            first = meta.get('regularMarketOpen') or opening_price(r, opened)
            if first:
                ref = round(first, digits)
                d = round(price - ref, digits)
                pct5 = d / ref * 100
        period = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        start, end, now = period.get('start'), period.get('end'), time.time()
        quiet = bool(start and end and start + QUIET_AFTER <= now < end and last_t < now - QUIET_AFTER)
        if quiet:
            pctw = None
        day = day_pct = None
        if not live:
            # Closed: show the official close and the whole day's change.
            official = meta.get('regularMarketPrice')
            if official:
                price = round(official, digits)
            prev = meta.get('previousClose') or meta.get('chartPreviousClose')
            if prev:
                day = round(price - prev, digits)
                day_pct = round(day / prev * 100, 3)
            pctw = None
        return {"s": sym, "p": price, "asOf": last_t, "d5": d, "live": live, "quiet": quiet, "day": day, "dayPct": day_pct,
                "pct5": round(pct5, 3) if pct5 is not None else None,
                "pctw": round(pctw, 3) if pctw is not None else None,
                "win": round(ALERT_WIN / 60), "alert": pctw is not None and abs(pctw) >= ALERT_PCT}
    except Exception as e:
        if errors is not None:
            errors[sym] = str(e)
        return None

def stale(sessions, now):
    """True when open markets traded today but nothing has updated lately.

    Needs 3+ symbols so one illiquid listing cannot trip it, and a trade since the
    open so an exchange holiday does not look like a frozen feed.
    """
    last = [t for start, end, t in sessions.values()
            if start and end and start + STALE_AFTER <= now < end and t >= start]
    return len(last) >= 3 and max(last) < now - STALE_AFTER

def ask(name, syms, keys):
    """One source's answer for syms: (rows by symbol, sessions, errors, why it failed)."""
    rows, sessions, errors, notice = [], {}, {}, ""
    if not providers.configured(name, keys):
        notice = "has no API key"
    elif name == "yahoo":
        with ThreadPoolExecutor(8) as ex:
            rows = list(ex.map(lambda s: quote(s, errors, sessions), syms))
        if not any(rows) and any(errors.get(s) != "HTTP 404" for s in syms):
            notice = "unavailable"
    else:
        try:
            now = time.time()
            charts = (providers.alpaca(syms, keys, now) if name == "alpaca"
                      else providers.finnhub(syms, keys, now, ALERT_WIN))
            rows = [quote(s, errors, sessions, charts[s]) if s in charts else None for s in syms]
        except Exception as e:
            notice = providers.reason(e)
    if notice:
        errors = {s: errors.get(s, notice) for s in syms}
    return {row["s"]: row for row in rows if row}, sessions, errors, notice

def report(syms):
    """Quotes from the selected source. Others fill gaps only when "useBackups" is on."""
    name = CFG.get("source") if CFG.get("source") in providers.NAMES else "yahoo"
    keys = providers.load_keys()
    chain = [name]
    if CFG.get("useBackups") is True:
        chain += [n for n in ("yahoo", "alpaca", "finnhub") if n != name and providers.configured(n, keys)]
    found, sessions, errors, covered, notice = {}, {}, {}, set(), ""
    for source in chain:
        # Ask a backup about symbols still missing, or silent in an open market.
        wanted = [s for s in syms if providers.supports(source, s) and (s not in found or found[s]["quiet"])]
        if not wanted:
            continue
        covered.update(wanted)
        rows, seen, problems, why = ask(source, wanted, keys)
        errors.update(problems)
        if source == name:
            notice = why
        for sym, row in rows.items():
            if sym not in found or row["asOf"] > found[sym]["asOf"]:
                if source != name:
                    row["via"] = providers.NAMES[source][0]
                found[sym] = row
                if sym in seen:
                    sessions[sym] = seen[sym]
    quotes = [found[s] for s in syms if s in found]
    failed = [s for s in syms if s in covered and s not in found]
    # A 404 is a bad symbol, not an outage, unless nothing at all came back.
    broken = sum(errors.get(s) != "HTTP 404" for s in failed)
    return {"active": True, "quotes": quotes, "failed": failed, "order": syms,
            "unsupported": [s for s in syms if s not in covered],
            "source": providers.NAMES[name], "notice": notice,
            "backup": bool(notice) and any("via" in q for q in quotes),
            "feedDown": bool(covered) and (not quotes or broken * 2 > len(covered)),
            "stale": stale(sessions, time.time()), "wakeAt": wake_at(sessions, time.time())}

if __name__ == "__main__":
    print(json.dumps(report(symbols()) if active() else {"active": False, "quotes": []}))
