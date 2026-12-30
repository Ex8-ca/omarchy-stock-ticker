"""Exercise the ticker and terminal probe offline at the Yahoo response boundary."""
import contextlib
import datetime
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

import configure
import yahoo


def chart(points=(), **meta):
    result = {'meta': meta, 'indicators': {'quote': [{}]}}
    if points:
        result['timestamp'] = [t for t, price in points]
        result['indicators']['quote'][0]['close'] = [price for t, price in points]
    return result


def quotes(response):
    with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home):
        config = Path(home) / '.config/omarchy/stock-ticker.json'
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({'symbols': ['TEST']}))
        out = io.StringIO()
        with patch.object(yahoo, 'chart', return_value=response), contextlib.redirect_stdout(out):
            runpy.run_path(str(Path(__file__).with_name('fetch.py')), run_name='__main__')
        return json.loads(out.getvalue())['quotes']


class QuoteTests(unittest.TestCase):
    def test_old_trades_do_not_create_short_window_moves(self):
        row, = quotes(chart([(1798561140, 0.175), (1798571820, 0.17)]))
        self.assertEqual(row['p'], 0.17)
        self.assertIsNone(row['d5'])
        self.assertIsNone(row['pctw'])
        self.assertFalse(row['alert'])

    def test_preserve_fractional_cent_prices_and_declines(self):
        row, = quotes(chart([(1000, 0.18), (1300, 0.174999997)]))
        self.assertEqual(row['p'], 0.175)
        self.assertEqual(row['d5'], -0.005)
        self.assertLess(row['pct5'], 0)
        self.assertIsNone(row['pctw'])

    def test_normal_five_and_fifteen_minute_moves_are_independent(self):
        row, = quotes(chart([(1000, 100), (1600, 108), (1900, 106)]))
        self.assertEqual(row['d5'], -2)
        self.assertEqual(row['pctw'], 6)
        self.assertTrue(row['alert'])

    def test_unusable_metadata_is_not_a_quote(self):
        for response in [chart(regularMarketPrice=1.25), chart(regularMarketTime=123, regularMarketPrice=-1),
                         chart(regularMarketTime=123, regularMarketPrice=float('nan'))]:
            self.assertEqual(quotes(response), [])

    def test_metadata_only_quote_has_price_but_no_invented_moves(self):
        response = chart(regularMarketPrice=1.25, regularMarketTime=1798577858, currency='USD')
        rows = quotes(response)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['p'], 1.25)
        self.assertEqual(rows[0]['asOf'], 1798577858)
        self.assertIsNone(rows[0]['d5'])
        self.assertIsNone(rows[0]['pct5'])
        self.assertIsNone(rows[0]['pctw'])
        self.assertFalse(rows[0]['alert'])
        with patch.object(yahoo, 'chart', return_value=response):
            self.assertEqual(configure.probe('TEST'), (True, 'TEST 1.25 USD'))


class ClosedMarketTests(unittest.TestCase):
    def quote(self, start, end):
        period = {'regular': {'start': start, 'end': end}}
        row, = quotes(chart([(1000, 100), (1300, 101)], currentTradingPeriod=period,
                            regularMarketPrice=102, previousClose=100))
        return row

    def test_move_shows_seconds_after_the_open(self):
        response = chart([(1000, 101)], currentTradingPeriod={'regular': {'start': 1000, 'end': 4102444800}})
        response['indicators']['quote'][0]['open'] = [100]
        row, = quotes(response)
        self.assertEqual((row['d5'], row['pct5']), (1, 1))

    def test_open_market_without_recent_trades_is_quiet(self):
        period = {'regular': {'start': 1000, 'end': 4102444800}}
        row, = quotes(chart([(1000, 100)], currentTradingPeriod=period))
        self.assertTrue(row['live'] and row['quiet'])

    def test_extra_polls_follow_the_open(self):
        import fetch
        sessions = {'A': (1000, 2000, 900)}
        self.assertEqual([fetch.wake_at(sessions, now) for now in (900, 1006, 1021, 1041)],
                         [1005, 1020, 1040, None])

    def test_closed_shows_official_close_and_day_change(self):
        row = self.quote(500, 1400)
        self.assertFalse(row['live'])
        self.assertEqual((row['p'], row['day'], row['dayPct']), (102, 2, 2))

    def test_open_keeps_five_minute_move(self):
        row = self.quote(500, 4102444800)
        self.assertTrue(row['live'])
        self.assertEqual((row['p'], row['d5'], row['day']), (101, 1, None))


class SourceTests(unittest.TestCase):
    KEYS = {'alpacaKeyId': 'test-key-id', 'alpacaSecret': 'test-secret', 'finnhubKey': 'test-finnhub'}

    def report(self, source, syms, get_json, yahoo_chart):
        import fetch
        import providers
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, HOME=home), \
                patch.dict(fetch.CFG, {'source': source}), \
                patch.object(providers, 'load_keys', return_value=self.KEYS), \
                patch.object(yahoo, 'get_json', side_effect=get_json), \
                patch.object(yahoo, 'chart', side_effect=yahoo_chart):
            return fetch.report(syms)

    def test_chosen_source_with_yahoo_for_other_markets(self):
        def get_json(url, headers=None, timeout=15):
            self.assertEqual(headers['X-Finnhub-Token'], 'test-finnhub')
            return {'c': 50.0, 'pc': 40.0, 't': 1000}
        r = self.report('finnhub', ['AAPL', 'VFV.TO'], get_json, lambda s, timeout=15: chart([(1000, 7.0)]))
        self.assertEqual([(q['s'], q['p']) for q in r['quotes']], [('AAPL', 50.0), ('VFV.TO', 7.0)])
        self.assertEqual(r['fallback'], '')

    def test_rejected_key_falls_back_and_says_so(self):
        def get_json(url, headers=None, timeout=15):
            raise ValueError('HTTP 401')
        r = self.report('alpaca', ['AAPL'], get_json, lambda s, timeout=15: chart([(1000, 7.0)]))
        self.assertEqual(r['fallback'], 'Alpaca rejected the key — using Yahoo')
        self.assertFalse(r['feedDown'])

    def test_quiet_iex_symbol_is_taken_from_yahoo(self):
        import providers

        def get_json(url, headers=None, timeout=15):
            if 'snapshots' in url:
                return {'AAPL': {'latestTrade': {'t': '2026-12-29T20:59:00Z', 'p': 9.0},
                                 'dailyBar': {'c': 9.0}, 'prevDailyBar': {'c': 8.0}}}
            return {'bars': {}}
        with patch.object(providers.yahoo, 'get_json', side_effect=get_json):
            mid_session = providers.stamp('2026-12-30T15:00:00')
            self.assertEqual(providers.alpaca(['AAPL'], self.KEYS, mid_session), {})

    def test_yahoo_outage_uses_alpaca(self):
        def get_json(url, headers=None, timeout=15):
            if 'snapshots' in url:
                return {'AAPL': {'latestTrade': {'t': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'p': 9.0},
                                 'dailyBar': {'c': 9.0}, 'prevDailyBar': {'c': 8.0}}}
            return {'bars': {}, 'next_page_token': None}

        def down(s, timeout=15):
            raise TimeoutError('timed out')
        r = self.report('yahoo', ['AAPL'], get_json, down)
        self.assertEqual(r['quotes'][0]['p'], 9.0)
        self.assertEqual(r['fallback'], 'Yahoo unavailable — using Alpaca')


class FeedHealthTests(unittest.TestCase):
    def report(self, outcomes):
        import fetch

        def fake(sym, timeout=15):
            if outcomes[sym]:
                raise ValueError(outcomes[sym])
            return chart([(1000, 1.0)])

        import providers
        # Never read the developer's own keys or chosen source.
        with patch.object(providers, 'load_keys', return_value={}), patch.dict(fetch.CFG, {'source': 'yahoo'}), \
                patch.object(yahoo, 'chart', side_effect=fake):
            return fetch.report(list(outcomes))

    def test_outage_and_bad_symbol(self):
        self.assertTrue(self.report({'A': 'HTTP 429', 'B': 'timed out'})['feedDown'])
        self.assertTrue(self.report({'A': 'HTTP 404'})['feedDown'])
        r = self.report({'A': None, 'B': 'HTTP 404', 'C': 'HTTP 404'})
        self.assertFalse(r['feedDown'])
        self.assertEqual(r['failed'], ['B', 'C'])

    def test_stale_only_after_trading_today(self):
        import fetch
        now, start, end = 10000, 1000, 20000
        rows = lambda t: {s: (start, end, t) for s in 'ABC'}
        self.assertTrue(fetch.stale(rows(5000), now))
        self.assertFalse(fetch.stale(rows(9500), now))
        self.assertFalse(fetch.stale(rows(500), now))    # holiday: no trade since open
        self.assertFalse(fetch.stale(rows(5000), 30000))  # market closed

