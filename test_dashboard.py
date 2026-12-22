import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import dashboard as D
REAL_BOARDS_CHANNEL = D.BOARDS_CHANNEL
import health
from test_health import FakeHttp, NOW, iso

TRADES = [{'label': 'Illinois to LOSE', 'kind': 'game', 'price': .02, 'status': 'lost', 'pnl': -9.99, 'cost': 9.99,
           'opened_at': '2026-11-27T04:41:00+00:00'},                                   # before the record starts
          {'label': 'Bills wins by over 12.5', 'kind': 'lines', 'price': .59, 'status': 'open',
           'opened_at': '2026-12-02T04:43:00+00:00'},
          {'label': 'Magic wins by over 1.5', 'kind': 'lines', 'price': .57, 'status': 'won', 'pnl': 7.51, 'cost': 9.99,
           'opened_at': '2026-12-02T04:40:00+00:00', 'clv': {'status': 'ok', 'cents': .02}},
          {'label': 'Wolves wins by over 1.5', 'kind': 'lines', 'price': .64, 'status': 'lost', 'pnl': -9.85,
           'cost': 9.85, 'opened_at': '2026-12-02T02:52:00+00:00', 'clv': {'status': 'ok', 'cents': -.01}},
          {'label': 'Lakers to win', 'kind': 'game', 'price': .55, 'status': 'won', 'pnl': 8.0, 'cost': 9.9,
           'opened_at': '2026-12-03T01:00:00+00:00'}]
WHALES = {'whales': [{'dollars': 10281, 'team': 'Kansas City', 'price': .55, 'matchup': 'Kansas City vs Los Angeles R',
                      'at': iso(NOW - dt.timedelta(hours=2))}, {'dollars': 1200, 'team': 'Tinybuyer', 'price': .5, 'at': iso(NOW)}]}
MEME = {'version': 'v2', 'version_text': 'bought right after the BUY post',
        'scoreboard': {'trades': 3, 'closed': 2, 'open': 1, 'wins': 1, 'losses': 1, 'avg_return': .05, 'pnl': 1.0},
        'graduate_scoreboard': {'trades': 0},
        'v1_scoreboard': {'closed': 5, 'wins': 1, 'losses': 4, 'pnl': -15.55},
        'practice_scoreboard': {'trades': 6, 'closed': 6, 'wins': 3, 'losses': 3, 'pnl': -0.89}}
TRACK = {'alerts': [{'results': {'7': {'ret': .05, 'spy': .01}}}, {'results': {'7': {'ret': -.02, 'spy': .01}}}, {'results': {}}]}


class Dash(FakeHttp):
    def __init__(self, **kw):
        FakeHttp.__init__(self, **kw)
        self.msgs = {}

    def __call__(self, url, method='GET', body=None, headers=None, auth=None, timeout=20):
        if '/contents/paper_trades.json' in url: return 200, json.dumps(TRADES).encode(), {}
        if '/contents/reports/whales-report.json' in url: return 200, json.dumps(WHALES).encode(), {}
        if 'meme-radar/radar-data/summary.json' in url: return 200, json.dumps(MEME).encode(), {}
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
        self.addCleanup(setattr, D, 'BOARDS_CHANNEL', D.BOARDS_CHANNEL)
        D.BOARDS_CHANNEL = 'dashboard'          # the fake server's boards channel; the real one is #live-boards (below)
        d = Path(tempfile.mkdtemp())
        self.state, self.hstate = d / 'dash.json', d / 'health.json'
        self.hstate.write_text(json.dumps({'bad': {}, 'checked_at': NOW.isoformat()}))

    def go(self, h):
        D.main(now=NOW, env={'DISCORD_BOT_TOKEN': 'b', 'STARTER_TOKEN': 't'}, http=h, state_path=self.state, health_path=self.hstate)
        return h

    def test_posts_five_boards_then_edits(self):
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['POST'] * 5)
        text = json.dumps([p[2] for p in h.posts], ensure_ascii=False)
        self.assertIn('All systems running', text)
        self.assertIn('**Record:** 2–1 · 67% wins · 1 open', text)   # only picks since RECORD_SINCE
        self.assertIn('**Paper P&L:** +$5.66', text)
        self.assertIn('**Closing price:** +0.5¢ per pick on average (2 checked)', text)
        self.assertIn('1–1 · 50% wins · 1 open', text)                  # spreads & totals row
        self.assertIn('Game winners (paused)', text); self.assertNotIn('Weather', text)
        self.assertNotIn('Illinois', text)                              # older pick left out
        self.assertLess(text.index('Lakers'), text.index('Bills'))      # newest first
        self.assertIn('❌ Wolves wins by over 1.5 @ 64¢ · −$9.85', text)
        self.assertIn('10.3K', text); self.assertNotIn('Tinybuyer', text)
        self.assertIn('beat it 1 of 2', text)
        self.assertIn('🐸 Meme radar · paper results (v2)', text)
        self.assertIn('1–1 · 50% wins · 1 open', text); self.assertIn('Avg +5.0% per trade · +$1.00', text)
        self.assertNotIn('Graduates', text); self.assertNotIn('−$0.89', text)   # empty board and near-misses left out
        self.assertIn('Earlier version (v1): alerts 1–4 (−$15.55)', text)
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['PATCH'] * 5)

    def test_never_posts_into_the_web_dashboard_channel(self):
        self.assertEqual(REAL_BOARDS_CHANNEL, 'live-boards')
        D.BOARDS_CHANNEL = REAL_BOARDS_CHANNEL         # the real setting (2026-12-22): #dashboard holds the web dashboard link
        self.assertEqual(self.go(Dash()).posts, [])

    def test_other_dashboard_channels_are_left_alone(self):
        class Preview(Dash):
            def __call__(self, url, *a, **k):
                r = super().__call__(url, *a, **k)
                if url.endswith('/channels'):
                    r = (r[0], json.dumps([dict(c, name=c['name'].replace('dashboard', 'dashboard-preview')) for c in json.loads(r[1])]).encode()) + tuple(r[2:])
                return r
        self.assertEqual(self.go(Preview()).posts, [])

    def test_status_wording(self):
        self.hstate.write_text(json.dumps({'bad': {'📈 Kalshi main scan': 'x'}, 'checked_at': NOW.isoformat()}))
        h = self.go(Dash())
        self.assertIn('1 of 11 scanners catching up', json.dumps(h.posts[0][2], ensure_ascii=False))
        desc = json.dumps(h.posts[0][2], ensure_ascii=False)
        self.assertIn('🟢 Meme radar', desc); self.assertNotIn('Starter', desc); self.assertNotIn('Smart money', desc)

    def test_private_scanners_stay_off_the_members_page(self):
        self.hstate.write_text(json.dumps({'bad': {'🧠 Smart money': 'x'}, 'checked_at': NOW.isoformat()}))
        h = self.go(Dash())
        self.assertIn('All scanners running', json.dumps(h.posts[0][2], ensure_ascii=False))
        self.assertTrue(health.PRIVATE_CHECKS <= {c[0] for c in health.CHECKS})

    def test_no_picks_yet(self):
        emb = D.kalshi_embed(TRADES[:1], None)
        self.assertIn('No picks yet since Dec 2', emb['description'])
        self.assertIn('loading', D.kalshi_embed(None, None)['description'])

    def test_record_and_win_rate(self):
        self.assertEqual(D.record({'won': 0, 'lost': 0, 'open': 6}), '0–0 · 6 open')   # no win % before anything settles
        self.assertEqual(D.record({'won': 2, 'lost': 1}), '2–1 · 67% wins')

    def test_latest_picks_fit_the_field(self):
        many = [{'label': 'Team %d wins by over 10.5 points in a long market name' % i, 'price': .5, 'status': 'open',
                 'kind': 'lines', 'opened_at': '2026-12-%02dT01:00:00+00:00' % (i % 28 + 2)} for i in range(40)]
        emb = D.kalshi_embed(many, None)
        latest = emb['fields'][-1]['value']
        self.assertLessEqual(len(latest), 1024)
        self.assertIn('earlier picks', latest)

    def test_meme_board_without_data(self):
        self.assertIn('loading', D.meme_embed(None)['description'])
        self.assertIn('No trades yet', D.meme_embed({'version': 'v2', 'scoreboard': {'trades': 0}})['description'])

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
