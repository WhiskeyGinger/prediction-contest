import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import dashboard as D
REAL_BOARDS_CHANNEL = D.BOARDS_CHANNEL
import health
from test_health import FakeHttp, NOW, iso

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
        if 'Kalshi-Formula-6' in url: raise AssertionError('the boards must not read Kalshi data')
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

    def test_posts_three_boards_then_edits(self):
        self.addCleanup(setattr, health, 'PAUSED', health.PAUSED)
        health.PAUSED = {'Kalshi-Formula-6': 'on hold'}                 # as in production: its scans stay off the status board
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['POST'] * 3)
        text = json.dumps([p[2] for p in h.posts], ensure_ascii=False)
        self.assertIn('All systems running', text)
        self.assertNotIn('kalshi', text.lower())                        # removed from the server (owner, Dec 20)
        self.assertIn('beat it 1 of 2', text)
        self.assertIn('🐸 Meme radar · paper results (v2)', text)
        self.assertIn('1–1 · 50% wins · 1 open', text); self.assertIn('Avg +5.0% per trade · +$1.00', text)
        self.assertNotIn('Graduates', text); self.assertNotIn('−$0.89', text)   # empty board and near-misses left out
        self.assertIn('Earlier version (v1): alerts 1–4 (−$15.55)', text)
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['PATCH'] * 3)

    def old_state(self):
        self.go(Dash())                                                 # learns the channel id and the three boards
        st = json.loads(self.state.read_text()); st['ids'].update(kalshi='m91', whales='m92')
        self.state.write_text(json.dumps(st))

    def test_old_kalshi_boards_are_retired_once_and_never_deleted(self):
        self.old_state()
        h = self.go(Dash())
        self.assertEqual([p[0] for p in h.posts], ['PATCH'] * 5)
        self.assertEqual([p[1].rsplit('/', 1)[1] for p in h.posts[:2]], ['m91', 'm92'])
        self.assertTrue(all(p[2]['embeds'] == [D.RETIRED_NOTE] for p in h.posts[:2]))
        self.assertNotIn('kalshi', json.dumps(h.posts[0][2]).lower())
        self.assertEqual([p[0] for p in self.go(Dash()).posts], ['PATCH'] * 3)   # the next hour: only the live boards

    def test_a_failed_retire_is_tried_again_and_a_repost_leaves_it_alone(self):
        class Busy(Dash):
            def __call__(self, url, method='GET', *a, **k):
                if method == 'PATCH':
                    self.posts.append((method, url, None)); return 500, b'', {}
                return super().__call__(url, method, *a, **k)
        self.old_state()
        h = self.go(Busy())                                             # every edit fails: the live boards are reposted
        self.assertFalse([p for p in h.posts if p[0] == 'DELETE' and p[1].endswith(('/m91', '/m92'))])
        self.assertEqual(json.loads(self.state.read_text())['ids']['kalshi'], 'm91')
        self.assertEqual([p[0] for p in self.go(Dash()).posts], ['PATCH'] * 5)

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

    def test_record_and_win_rate(self):
        self.assertEqual(D.record({'won': 0, 'lost': 0, 'open': 6}), '0–0 · 6 open')   # no win % before anything settles
        self.assertEqual(D.record({'won': 2, 'lost': 1}), '2–1 · 67% wins')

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
