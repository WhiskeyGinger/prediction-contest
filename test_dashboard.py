import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import dashboard as D
import health
from test_health import FakeHttp, NOW, iso

PAPER = {'by_kind': {'game': {'by_formula': {'v1': {'trades': 3, 'won': 0, 'lost': 3, 'pnl': -30, 'spent': 30},
                                             'v2': {'trades': 4, 'won': 3, 'lost': 1, 'pnl': 8.5, 'spent': 40, 'open': 0}},
                              'closing_price_by_formula': {'v2': {'n': 4, 'avg': 0.012}}}}}
WHALES = {'whales': [{'dollars': 10281, 'team': 'Kansas City', 'price': .55, 'matchup': 'Kansas City vs Los Angeles R',
                      'at': iso(NOW - dt.timedelta(hours=2))}, {'dollars': 1200, 'team': 'Tinybuyer', 'price': .5, 'at': iso(NOW)}]}
TRACK = {'alerts': [{'results': {'7': {'ret': .05, 'spy': .01}}}, {'results': {'7': {'ret': -.02, 'spy': .01}}}, {'results': {}}]}


class Dash(FakeHttp):
    def __init__(self, **kw):
        FakeHttp.__init__(self, **kw)
        self.msgs = {}

    def __call__(self, url, method='GET', body=None, headers=None, auth=None, timeout=20):
        if '/contents/paper_summary.json' in url: return 200, json.dumps(PAPER).encode(), {}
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
        self.assertIn('3–1', text)                  # current formula only (v2), not v1's 0–3
        self.assertNotIn('0–3', text)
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
