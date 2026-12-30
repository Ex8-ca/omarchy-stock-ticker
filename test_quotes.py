"""Exercise the ticker and terminal probe offline at the Yahoo response boundary."""
import contextlib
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
