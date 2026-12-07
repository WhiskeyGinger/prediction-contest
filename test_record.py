import json
import unittest

import record as R

K = [{'ticker': 'A', 'side': 'YES', 'kind': 'lines', 'formula': 'v2', 'label': 'Lions by 3+', 'price': 0.5, 'cost': 10,
      'opened_at': '2026-12-01T18:00:00+00:00', 'settled_at': '2026-12-02T03:00:00+00:00', 'status': 'won', 'pnl': 9.5},
     {'ticker': 'B', 'side': 'NO', 'kind': 'lines', 'formula': 'v2', 'label': 'Over 45.5', 'price': 0.6, 'cost': 10,
      'opened_at': '2026-12-03T18:00:00+00:00', 'status': 'open', 'pnl': None},
     {'ticker': 'C', 'side': 'YES', 'kind': 'weather', 'formula': 'v1', 'label': 'Chicago high 40+', 'price': 0.3, 'cost': 10,
      'opened_at': '2026-11-20T18:00:00+00:00', 'settled_at': '2026-11-21T03:00:00+00:00', 'status': 'lost', 'pnl': -10}]
CSV = ('opened,closed,symbol,mint,strategy,practice,status,reason,pnl,version,posted_at\n'
       '2026-12-01T00:00:00+00:00,2026-12-01T05:00:00+00:00,FROG,m1,graduate,False,closed,take_profit,5.0,v2,2026-12-01T00:00:10+00:00\n'
       '2026-12-01T00:00:00+00:00,,PRAC,m2,graduate,True,closed,take_profit,5.0,v2,\n'
       '2026-12-01T00:00:00+00:00,,RAD,m3,radar,False,closed,stop_loss,-3,v2,\n'
       '2026-11-20T00:00:00+00:00,2026-11-20T05:00:00+00:00,OLD,m4,graduate,False,closed,stop_loss,-3.0,v1,\n')


class Record(unittest.TestCase):
    def test_rows_and_split(self):
        k, m = R.kalshi_rows(K), R.meme_rows(CSV)
        self.assertEqual([r['what'] for r in m], ['$FROG', '$OLD'])           # practice and radar rows are left out
        live, cur, retired = R.split(k, m)
        self.assertEqual(([r['what'] for r in live], [r['what'] for r in cur]), (['Lions by 3+', 'Over 45.5'], ['$FROG']))
        self.assertEqual(sorted(r['what'] for r in retired), ['$OLD', 'Chicago high 40+'])
        s = R.stats(live)
        self.assertEqual((s['wins'], s['losses'], s['open'], s['pnl']), (1, 0, 1, 9.5))

    def test_page_shows_everything_and_escapes(self):
        k = R.kalshi_rows(K + [dict(K[0], label='<script>x</script>', ticker='D')])
        page = R.page(k, R.meme_rows(CSV), R.dt.datetime(2026, 12, 7, tzinfo=R.dt.timezone.utc), 'https://discord.gg/abc')
        self.assertIn('Retired and paused formulas', page)
        self.assertIn('Chicago high 40+', page)                             # losses stay on the page
        self.assertNotIn('<script>x', page)
        self.assertIn('https://discord.gg/abc', page)
        self.assertIn('<svg', page)

    def test_main_writes_summary(self):
        import tempfile, pathlib
        R.gh_raw, old_gh = (lambda *a, **k: json.dumps(K)), R.gh_raw
        R.get, old_get = (lambda *a, **k: CSV), R.get
        try:
            out = pathlib.Path(tempfile.mkdtemp())
            self.assertEqual(R.main(env={'STARTER_TOKEN': 't'}, out=out), 0)
            data = json.loads((out / 'record.json').read_text())
            self.assertEqual(data['kalshi_live']['wins'], 1)
            self.assertTrue((out / 'index.html').exists())
        finally:
            R.gh_raw, R.get = old_gh, old_get


if __name__ == '__main__':
    unittest.main()
