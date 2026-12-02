import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import dashboard as D
import health
from test_health import FakeHttp, NOW, iso

PAPER = {'closing_price': {'n': 7, 'avg': 0.012},
         'by_kind': {'game': {'all': {'trades': 7, 'won': 3, 'lost': 4, 'pnl': -21.5, 'spent': 70}},
                     'lines': {'all': {'trades': 2, 'open': 2, 'won': 0, 'lost': 0, 'pnl': 0, 'spent': 0}}}}
TRADES = [{'label': 'Illinois to LOSE', 'price': .02, 'status': 'lost', 'pnl': -9.99, 'opened_at': '2026-11-27T04:41'},
          {'label': 'Bills wins by over 12.5', 'price': .59, 'status': 'open', 'opened_at': '2026-12-02T04:43'}]
WHALES = {'whales': [{'dollars': 10281, 'team': 'Kansas City', 'price': .55, 'matchup': 'Kansas City vs Los Angeles R',
                      'at': iso(NOW - dt.timedelta(hours=2))}, {'dollars': 1200, 'team': 'Tinybuyer', 'price': .5, 'at': iso(NOW)}]}
TRACK = {'alerts': [{'results': {'7': {'ret': .05, 'spy': .01}}}, {'results': {'7': {'ret': -.02, 'spy': .01}}}, {'results': {}}]}


class Dash(FakeHttp):
    def __init__(self, **kw):
        FakeHttp.__init__(self, **kw)
        self.msgs = {}

    def __call__(self, url, method='GET', body=None, headers=None, auth=None, timeout=20):
        if '/contents/paper_summary.json' in url: return 200, json.dumps(PAPER).encode(), {}
        if '/contents/paper_trades.json' in url: return 200, json.dumps(TRADES).encode(), {}
        if '/contents/reports/whales-report.json' in url: return 200, json.dumps(WHALES).encode(), {}
        if '/contents/track.json' in url: return 200, json.dumps(TRACK).encode(), {}
        if url.startswith(health.DISCORD_API + '/channels/'):
            self.posts.append((method, url, body))
            if method == 'POST':
                mid = 'm%d' % len(self.posts); self.msgs[mid] = body; return 200, json.dumps({'id': mid}).encode(), {}
            if method == 'PATCH':
                return (200, b'{}', {}) if url.rsplit('/', 1)[1] in self.msgs or url.rsplit('/', 1)[1].startswith('m') else (404, b'', {})
            return 204, b'', {}
        return FakeHttp.__call__(self, url, method, body, headers, auth, timeout)


class Dashboard(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.state, self.hstate = d / 'dash.json', d / 'health.json'
        self.hstate.write_text(json.dumps({'bad': {}, 'checked_at': NOW.isoformat()}))

    def go(self, h):
        D.main(now=NOW, env={'DISCORD_BOT_TOKEN': 'b', 'STARTER_TOKEN': 't'}, http=h, state_path=self.state, health_path=self.hstate)
        return h

    def test_posts_four_boards_then_edits(self):
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['POST'] * 4)
        text = json.dumps([p[2] for p in h.posts], ensure_ascii=False)
        self.assertIn('All systems running', text)
        self.assertIn('**Record:** 3–4 · 43% wins · 2 open', text)   # every pick type and formula version
        self.assertIn('Game winners (paused)', text); self.assertIn('Spreads & totals', text)
        self.assertNotIn('Starting soon', text)                         # no picks of that type: no row
        self.assertIn('⏳ Bills wins by over 12.5 @ 59¢', text)
        self.assertLess(text.index('Bills'), text.index('Illinois'))   # newest first
        self.assertIn('❌ Illinois to LOSE @ 2¢ · −$9.99', text)
        self.assertIn('10.3K', text); self.assertNotIn('Tinybuyer', text)
        self.assertIn('beat it 1 of 2', text)
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['PATCH'] * 4)

    def test_status_wording(self):
        self.hstate.write_text(json.dumps({'bad': {'📈 Kalshi main scan': 'x'}, 'checked_at': NOW.isoformat()}))
        h = self.go(Dash())
        self.assertIn('1 of 11 scanners catching up', json.dumps(h.posts[0][2], ensure_ascii=False))

    def test_no_picks_yet(self):
        emb = D.kalshi_embed({'by_kind': {}}, None)
        self.assertIn('No picks yet', emb['description'])

    def test_record_and_win_rate(self):
        self.assertEqual(D.record({'won': 0, 'lost': 0, 'open': 6}), '0–0 · 6 open')   # no win % before anything settles
        self.assertEqual(D.record({'won': 2, 'lost': 1}), '2–1 · 67% wins')

    def test_latest_picks_fit_the_field(self):
        many = [{'label': 'Team %d wins by over 10.5 points in a long market name' % i, 'price': .5, 'status': 'open',
                 'opened_at': '2026-12-%02d' % (i % 28 + 1)} for i in range(40)]
        emb = D.kalshi_embed(PAPER, None, many)
        latest = emb['fields'][-1]['value']
        self.assertLessEqual(len(latest), 1024)
        self.assertIn('earlier picks', latest)

    def test_needs_dashboard_channel(self):
        class NoDash(Dash):
            def discord(s, path):
                st, body, h = Dash.discord(s, path)
                if path.endswith('/channels'):
                    body = json.dumps([c for c in json.loads(body) if 'dashboard' not in c['name']]).encode()
                return st, body, h
        h = self.go(NoDash())
        self.assertEqual(h.posts, [])


if __name__ == '__main__':
    unittest.main()
