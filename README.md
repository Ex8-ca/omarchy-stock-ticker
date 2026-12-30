# Stock Ticker

A scrolling stock ticker docked just under the Omarchy bar. Each symbol shows its price and a green ▲ / red ▼ with the move over the last 5 minutes. Colors and font follow your Omarchy theme.

## Install

Requires Omarchy Shell (tested on Omarchy 4.6.1), Python 3, and internet access for Yahoo Finance. The helpers use Python's standard library; no API key or extra Python packages are required. Licensed under [MIT](LICENSE).

```sh
omarchy plugin add https://github.com/ex8-ca/omarchy-stock-ticker.git --enable
```

### Migrate from the retired plugin ID

The marketplace retired `io.github.ex8-ca.stock-ticker`. If you have the old plugin installed, disable it before installing the replacement so you don't run two ticker strips:

```sh
omarchy plugin disable io.github.ex8-ca.stock-ticker
omarchy plugin add https://github.com/ex8-ca/omarchy-stock-ticker.git --enable
```

Both versions use `~/.config/omarchy/stock-ticker.json`; no settings need to be copied. For this ID change, install the replacement with `add` rather than updating the old checkout in place. Restart the shell once if the older service remains visible or the new settings command is not registered.

### Update the current plugin

```sh
omarchy plugin update io.github.ex8-ca.stock-ticker-panel
```

## Configure

Optional `~/.config/omarchy/stock-ticker.json` (default is a list of ~17 large caps and ETFs):

```json
{ "symbols": ["AAPL", "NVDA", "TSLA", "SPY"] }
```

If the selected source stops returning prices (or most requests fail) for two polls in a row, a red warning is pinned to the strip, a desktop notification is sent, and the last good prices stay visible with their time. The same happens if open markets traded today but nothing has updated for 20 minutes. A second notification follows on recovery. Individual symbols with no data are named on the strip.

While a symbol's regular session is closed it is greyed out and shows the whole day's change from the previous close. Once its market opens and trades, it turns red/green with the 5-minute move (for the first five minutes, the move from the opening price, first shown about 5 seconds after the open).

### Data source

Pick Yahoo (default, no key), Alpaca or Finnhub in the settings panel. Alpaca and Finnhub need your own free key and cover US stocks and ETFs only. By default only the selected source is used: symbols it does not cover are greyed out, and if it fails the strip says so. Turn on "Use backup sources" to fill those gaps from Yahoo and any other source with a key; backup prices are marked Y, A or F. Keys are stored in `~/.config/omarchy/stock-ticker-keys.json`, readable only by you. Alpaca's free prices come from the IEX exchange, so they can differ slightly from the full market. Finnhub's free plan has no minute bars, so 5-minute arrows appear after five minutes of running.

A symbol with no trade for 10 minutes while its market is open is greyed out with the time of its last trade. A symbol the feeds return nothing for is shown greyed as "no feed".

Quotes refresh every 60 seconds. Prices are in the listing's currency (for example, CAD for `.TO` and `.CN`). Before the open, the strip shows the last regular session, not premarket trades.

When Yahoo provides a timestamped last price but no minute bars, the ticker still shows the price. A dash instead of an arrow means there is no comparable trade in the five-minute reference minute. Move alerts also require a trade in the corresponding reference minute. This avoids treating a gap of hours between trades as a five-minute move.

## Settings panel

Right-click the scrolling strip to open a native Omarchy settings panel. Edit the watchlist, the optional schedule, and move alerts, then select **Save**. Use **Tab** to move between controls, **Ctrl+Enter** to save, or **Esc** to discard unsaved changes. The ticker starts a refresh after saving.

If the strip is hidden or has no quotes, open the panel from a terminal:

```sh
omarchy-shell io.github.ex8-ca.stock-ticker-panel settings
```

The panel uses the existing `~/.config/omarchy/stock-ticker.json` and preserves unrelated options. An empty watchlist uses the built-in symbols. The graphical panel checks symbol format without making network requests; the terminal editor can also check availability on Yahoo Finance.

Panel layout inspired by [Omarchy Markets](https://github.com/CostaFot/omarchy-markets).

![Stock Ticker settings panel with the schedule enabled](docs/settings.png)

### Terminal fallback

The terminal editor still works with the same file:

```sh
# Direct terminal editor:
python3 ~/.config/omarchy/plugins/io.github.ex8-ca.stock-ticker-panel/configure.py
# or, in a floating Omarchy terminal:
omarchy-launch-tui python3 ~/.config/omarchy/plugins/io.github.ex8-ca.stock-ticker-panel/configure.py
```

Arrow keys to move, Enter/space to edit or toggle, `s` to save, `q` to quit. In the symbols list, `a` adds (each symbol is checked against Yahoo first) and `d` deletes. Other keys in the config file are preserved. Changes apply within a minute.

## Schedule

By default the ticker runs all the time. To show it only at certain times, add a `schedule` (system local time, 24-hour). Outside the window the strip is hidden and no requests are made:

```json
{ "schedule": { "start": "06:00", "end": "17:00", "days": ["mon", "tue", "wed", "thu", "fri"] } }
```

`days` defaults to every day, `start`/`end` to the whole day; `start` later than `end` means an overnight window. The schedule is checked on each 60-second refresh, so changes take effect within a minute.

## Move alerts

If a symbol moves 5% or more over a 15-minute window (up or down), its entry in the strip flashes green/red and shows `⚠ +5.3% / 15m`. Tune it in the same config file:

```json
{ "alertPercent": 5, "alertWindowMinutes": 15 }
```

With reduced motion enabled in your theme the highlight stays steady instead of flashing.

## Data source and privacy

Quotes come from Yahoo Finance's public, unofficial chart endpoint (no API key), one request per symbol per minute, from `fetch.py` (Python 3 stdlib only). Data may be delayed and the endpoint can change or rate-limit. Outside market hours the arrows show the move across the last 5 minutes of the most recent session. Not financial advice.

Requests go through the shared `yahoo.py` helper (also used by the terminal editor's symbol check). It caps each response at 2 MiB and enforces a total 15-second deadline (10 seconds for the symbol check), so a huge or very slow response can't stall a refresh. `yahoo.py` must be installed next to `fetch.py` and `configure.py`.

Alpha Vantage's free tier (25 requests/day) is too small for per-minute multi-symbol updates, so it is not used.

## Remove

```sh
omarchy plugin remove io.github.ex8-ca.stock-ticker-panel
```
