import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import health

C = health.CENTRAL
NOW = dt.datetime(2026, 11, 30, 14, 0, tzinfo=C)          # Monday 2 PM Central


def run(hours_ago, status='completed', conclusion='success', length=0.05):
    start = NOW - dt.timedelta(hours=hours_ago)
    iso = lambda t: t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return {'created_at': iso(start), 'updated_at': iso(start + dt.timedelta(hours=length)), 'status': status, 'conclusion': conclusion}


def check(name):
    return next(c for c in health.CHECKS if c[0] == name)


class Judge(unittest.TestCase):
    def test_fresh_run_ok(self):
        self.assertTrue(health.judge(check('📈 Kalshi main scan'), [run(1)], NOW)[0])

    def test_gap_flagged(self):
        ok, line = health.judge(check('📈 Kalshi main scan'), [run(5)], NOW)
        self.assertFalse(ok); self.assertIn('no run for', line)

    def test_failure_flagged(self):
        ok, line = health.judge(check('🎮 Free games'), [run(0.5, conclusion='failure')], NOW)
        self.assertFalse(ok); self.assertIn('FAILED', line)

    def test_long_runner_in_progress_ok(self):
        self.assertTrue(health.judge(check('🐸 Meme radar'), [run(5, status='in_progress', conclusion=None)], NOW)[0])

    def test_long_runner_counts_from_end(self):  # started 6 h ago, finished 1 h ago: fine
        self.assertTrue(health.judge(check('🐸 Meme radar'), [run(6, length=5)], NOW)[0])

    def test_long_runner_gap(self):  # finished 3 h ago and nothing since: the 3 PM-10:48 PM gap
        self.assertFalse(health.judge(check('🐸 Meme radar'), [run(9, length=6)], NOW)[0])

    def test_short_job_stuck(self):
        ok, line = health.judge(check('📈 Kalshi main scan'), [run(2, status='in_progress', conclusion=None)], NOW)
        self.assertFalse(ok); self.assertIn('stuck', line)

    def test_weekday_scanner_off_on_weekend(self):
        sunday = dt.datetime(2026, 11, 29, 14, 0, tzinfo=C)
        ok, _ = health.judge(check('🏛️ Insider buys'), [run(50)], sunday)
        self.assertIsNone(ok)

    def test_monday_morning_grace(self):  # schedule starts 6 AM; last run Friday is fine until ~7:45
        early = dt.datetime(2026, 11, 30, 7, 0, tzinfo=C)
        self.assertIsNone(health.judge(check('🏛️ Insider buys'), [run(60)], early)[0])
        late = dt.datetime(2026, 11, 30, 9, 0, tzinfo=C)
        self.assertFalse(health.judge(check('🏛️ Insider buys'), [run(60)], late)[0])

    def test_pregame_evening_window_runs_past_midnight_check(self):
        night = dt.datetime(2026, 12, 1, 3, 0, tzinfo=C)
        self.assertIsNone(health.judge(check('⏰ Kalshi pre-game check'), [run(8)], night)[0])

    def test_unreadable(self):
        self.assertFalse(health.judge(check('📈 Kalshi main scan'), None, NOW)[0])


class Main(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / 'health.json'
        self.posts = []

    def post(self, url, method, body, msg_id=None):
        self.posts.append((method, msg_id, body))
        return (200, {}) if method == 'PATCH' else (200, {'id': 'm%d' % len(self.posts)})

    def go(self, runs_for):
        env = {'STARTER_TOKEN': 't', 'STATUS_WEBHOOK_URL': 'https://discord.com/api/webhooks/1/x', 'STATUS_PING_USER_ID': '42'}
        return health.main(now=NOW, env=env, get=lambda tok, repo, f: runs_for(f), post=self.post, state_path=self.tmp)

    def test_board_then_edit_and_alert_once(self):
        self.go(lambda f: [run(0.2)])
        self.assertEqual([p[0] for p in self.posts], ['POST'])           # board only, nothing wrong
        self.posts.clear()
        self.go(lambda f: [run(9)] if f == 'unified-research.yml' else [run(0.2)])
        self.assertEqual(self.posts[0][:2], ('PATCH', 'm1'))               # board edited in place
        alert = self.posts[1][2]['content']
        self.assertIn('Kalshi main scan', alert); self.assertIn('<@42>', alert)
        self.posts.clear()
        self.go(lambda f: [run(9)] if f == 'unified-research.yml' else [run(0.2)])
        self.assertEqual(len(self.posts), 1)                               # same problem: no repeat alert
        self.posts.clear()
        self.go(lambda f: [run(0.2)])
        self.assertIn('Back to normal', self.posts[1][2]['content'])

    def test_no_webhook_posts_nothing(self):
        rc = health.main(now=NOW, env={}, get=lambda *a: [run(0.2)], post=self.post, state_path=self.tmp)
        self.assertEqual(rc, 0); self.assertEqual(self.posts, [])

    def test_board_reposted_if_deleted(self):
        self.tmp.parent.mkdir(parents=True, exist_ok=True)
        self.tmp.write_text(json.dumps({'board_id': 'old', 'bad': {}}))
        def post(url, method, body, msg_id=None):
            self.posts.append(method); return (404, {}) if method == 'PATCH' else (200, {'id': 'new'})
        env = {'STATUS_WEBHOOK_URL': 'https://discord.com/api/webhooks/1/x'}
        health.main(now=NOW, env=env, get=lambda *a: [run(0.2)], post=post, state_path=self.tmp)
        self.assertEqual(self.posts, ['PATCH', 'POST'])
        self.assertEqual(json.loads(self.tmp.read_text())['board_id'], 'new')


if __name__ == '__main__':
    unittest.main()
