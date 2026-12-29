import datetime as dt
import json
import re
import tempfile
import unittest
from pathlib import Path

import health

SAVED_PAUSED = dict(health.PAUSED)
health.PAUSED.clear()   # the existing tests check the normal (not paused) behaviour

C = health.CENTRAL
NOW = dt.datetime(2026, 11, 30, 14, 0, tzinfo=C)          # Monday 2 PM Central
UTC = dt.timezone.utc
_ids = iter(range(1000, 10 ** 6))


def iso(t):
    return t.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def run(hours_ago, status='completed', conclusion='success', length=0.05, now=NOW):
    start = now - dt.timedelta(hours=hours_ago)
    return {'id': next(_ids), 'created_at': iso(start), 'run_started_at': iso(start),
            'updated_at': iso(start + dt.timedelta(hours=length)), 'status': status, 'conclusion': conclusion}


def snowflake(t):
    return str((int(t.timestamp() * 1000) - health.DISCORD_EPOCH_MS) << 22)


def check(name):
    return next(c for c in health.CHECKS if c[0] == name)


class FakeHttp:
    """Routes requests by URL. self.runs[file] -> runs; self.logs[file] -> log text; everything else healthy."""
    def __init__(self, runs=None, logs=None, token='t', expiry='2027-06-01 00:00:00 UTC', credits_log=None, bot=None,
                 services_down=(), contents=True):
        self.token, self.token_expiry = token, None
        self.runs, self.logs = runs or {}, logs or {}
        self.expiry, self.bot, self.down, self.contents = expiry, bot, set(services_down), contents
        self.calls, self.posts, self.dispatched = [], [], []
        self.run_file = {}

    def __call__(self, url, method='GET', body=None, headers=None, auth=None, timeout=20):
        self.calls.append((method, url))
        if url == health.WHISK3Y_HEALTH:   # X feed Worker status: healthy by default
            snap = {'checkedAt': iso(NOW), 'accounts': [{'account': 'a', 'status': 'ok', 'feed': {'source': 'fxtwitter'}}]}
            return 200, json.dumps({'lastSnapshot': snap}).encode(), {}
        if url.startswith(health.GH):
            self.token_expiry = self.expiry
            path = url[len(health.GH):]
            m = re.match(r'/repos/[^/]+/([^/]+)/actions/workflows/([^/]+)/runs', path)
            if m:
                runs = self.runs.get(m.group(2))
                if runs is None:
                    runs = [run(0.2)]
                for r in runs:
                    self.run_file[str(r['id'])] = m.group(2)
                return 200, json.dumps({'workflow_runs': runs}).encode(), {}
            m = re.match(r'/repos/[^/]+/([^/]+)/actions/workflows/([^/]+)/dispatches', path)
            if m:
                self.dispatched.append(m.group(2)); return 204, b'', {}
            m = re.match(r'/repos/[^/]+/[^/]+/actions/runs/(\d+)/jobs', path)
            if m:
                return 200, json.dumps({'jobs': [{'id': int(m.group(1))}]}).encode(), {}
            m = re.match(r'/repos/[^/]+/[^/]+/actions/jobs/(\d+)/logs', path)
            if m:
                return 200, self.logs.get(self.run_file.get(m.group(1)), 'all good').encode(), {}
            if '/actions/runs?' in path:
                return 200, json.dumps({'workflow_runs': [dict(run(10), id=1), dict(run(5), id=2)]}).encode(), {}
            if path.endswith('/timing'):
                return 200, json.dumps({'billable': {'UBUNTU': {'total_ms': 361000}}}).encode(), {}
            if '/branches/' in path:
                return 200, json.dumps({'commit': {'commit': {'committer': {'date': iso(NOW - dt.timedelta(hours=1))}}}}).encode(), {}
            if '/contents/paper_summary.json' in path:
                return (200, json.dumps({'overall': {'trades': 3, 'won': 1, 'lost': 2, 'pnl': -5, 'roi': -0.2}}).encode(), {}) if self.contents else (404, b'', {})
            if '/contents/shadow_summary.json' in path:
                d = {'tests': {'whale-test': {'kind': 'game', 'record': {'trades': 60, 'settled': 55, 'won': 30, 'lost': 25, 'pnl': 12.5, 'roi': 0.05},
                                              'closing_price': {'n': 45, 'avg': 0.01}},
                               'steam-test': {'kind': 'game', 'record': {'trades': 0}, 'closing_price': {}}}}
                return (200, json.dumps(d).encode(), {}) if self.contents else (404, b'', {})
            if '/pulls?' in path:
                return 200, json.dumps([{'number': 9, 'html_url': 'https://x/9', 'title': 'A fix'}] if 'meme-radar' in path else []).encode(), {}
            return 404, b'', {}
        if url.startswith(health.DISCORD_API):
            return self.discord(url[len(health.DISCORD_API):])
        if 'discord.com/api/webhooks' in url:
            self.posts.append((method, url, body))
            return (200, json.dumps({'id': 'm%d' % len(self.posts)}).encode(), {}) if method == 'POST' else (200, b'{}', {})
        if url.endswith('status.json') and 'raw.githubusercontent' not in url:
            return 200, json.dumps({'status': {'indicator': 'none', 'description': 'All Systems Operational'}}).encode(), {}
        if 'raw.githubusercontent.com' in url:
            return 200, json.dumps({'scoreboard': {'closed': 5, 'wins': 1, 'losses': 4, 'avg_return': -0.31, 'pnl': -15.5}}).encode(), {}
        name = next((s[0] for s in health.SERVICES if s[1] == url), None)
        return (None, b'', {}) if name in self.down else (200, b'{}', {})

    def gh(self, path, method='GET', body=None, raw=False):
        return health.Http.gh(self, path, method, body, raw)

    def discord(self, path):
        b = self.bot or {}
        gid, bot_role = '1', '2'
        perms = b.get('role_perms', sum(health.P[k] for k in health.BOT_NEEDS | {'THREADS', 'SEND_THREADS'}))
        data = {'/users/@me': {'id': '99'}, '/users/@me/guilds': [{'id': gid}],
                '/guilds/1/roles': [{'id': gid, 'permissions': str(health.P['POLLS'])}, {'id': bot_role, 'permissions': str(perms)}],
                '/guilds/1/members/99': {'roles': [bot_role]},
                '/guilds/1/channels': [{'id': str(i), 'name': n.replace("'", '’'), 'permission_overwrites': [],
                                        'last_message_id': b.get('last', {}).get(n, snowflake(NOW - dt.timedelta(hours=1)))}
                                       for i, n in enumerate(health.EXPECTED_CHANNELS + ['dashboard', 'pump-calls', 'x-feed', 'new-launches'])
                                       if n not in b.get('missing', ())]}
        return (200, json.dumps(data[path]).encode(), {}) if path in data else (404, b'', {})


class Judge(unittest.TestCase):
    def test_private_paper_tests_watched_but_hidden(self):
        for name, wf in (('📉 Bonded Dip test', 'bonddip.yml'), ('📊 Chart Filter test', 'chartfilter.yml')):
            c = check(name)
            self.assertEqual((c[1], c[2], c[7]), ('meme-radar', wf, True))
            self.assertTrue(c[6])                       # long runner: a run in progress counts as healthy
            self.assertIn(name, health.PRIVATE_CHECKS)  # never on the members' dashboard

    def test_replay_and_burner_tracer_watched_but_hidden(self):
        for name, wf in (('🧪 Strategy lab replay', 'replay.yml'), ('🕵️ Burner tracer', 'burners.yml')):
            c = check(name)
            self.assertEqual((c[1], c[2]), ('meme-radar', wf))
            self.assertIn(name, health.PRIVATE_CHECKS)

    def test_fresh_run_ok(self):
        self.assertEqual(health.judge(check('📈 Kalshi main scan'), [run(1)], NOW)[0], 'ok')

    def test_gap_flagged(self):
        st, line, kind = health.judge(check('📈 Kalshi main scan'), [run(5)], NOW)
        self.assertEqual((st, kind), ('bad', 'missed')); self.assertIn('no run for', line)

    def test_failure_flagged(self):
        st, line, kind = health.judge(check('🎮 Free games'), [run(0.5, conclusion='failure')], NOW)
        self.assertEqual((st, kind), ('bad', 'failed'))

    def test_long_runner_in_progress_ok(self):
        self.assertEqual(health.judge(check('🐸 Meme radar'), [run(5, status='in_progress', conclusion=None)], NOW)[0], 'ok')

    def test_queued_behind_running_watcher_ok(self):
        runs = [run(0.3, status='pending', conclusion=None), run(2, status='in_progress', conclusion=None)]
        self.assertEqual(health.judge(check('🐸 Meme radar'), runs, NOW)[0], 'ok')

    def test_stuck_in_queue(self):
        st, line, kind = health.judge(check('📈 Kalshi main scan'), [run(1, status='queued', conclusion=None)], NOW)
        self.assertEqual(kind, 'stuck'); self.assertIn('queue', line)

    def test_long_runner_counts_from_end(self):
        self.assertEqual(health.judge(check('🐸 Meme radar'), [run(6, length=5)], NOW)[0], 'ok')

    def test_long_runner_gap(self):
        self.assertEqual(health.judge(check('🐸 Meme radar'), [run(9, length=6)], NOW)[0], 'bad')

    def test_short_job_stuck(self):
        self.assertEqual(health.judge(check('📈 Kalshi main scan'), [run(2, status='in_progress', conclusion=None)], NOW)[2], 'stuck')

    def test_weekday_scanner_off_on_weekend(self):
        sunday = dt.datetime(2026, 11, 29, 14, 0, tzinfo=C)
        self.assertEqual(health.judge(check('🏛️ Insider buys'), [run(50)], sunday)[0], 'off')

    def test_monday_morning_grace(self):
        self.assertEqual(health.judge(check('🏛️ Insider buys'), [run(60)], dt.datetime(2026, 11, 30, 7, 0, tzinfo=C))[0], 'off')
        self.assertEqual(health.judge(check('🏛️ Insider buys'), [run(60)], dt.datetime(2026, 11, 30, 9, 0, tzinfo=C))[0], 'bad')

    def test_weekday_scanners_quiet_after_last_evening_run(self):
        # Insider buys' last start is ~5:22 PM and Congress trades' ~5:37 PM: the 7:22 / 8:22 PM checks must not flag them.
        mon = lambda h, m: dt.datetime(2026, 12, 7, h, m, tzinfo=C)
        self.assertEqual(health.judge(check('🏛️ Insider buys'), [run(2.0, now=mon(19, 22))], mon(19, 22))[0], 'off')
        self.assertEqual(health.judge(check('🏛️ Congress trades'), [run(2.75, now=mon(20, 22))], mon(20, 22))[0], 'off')
        # A missed 5:22 PM insider run is still caught at 6:22 PM, a missed 5:37 PM Congress run at 7:22 PM.
        self.assertEqual(health.judge(check('🏛️ Insider buys'), [run(2.0, now=mon(18, 22))], mon(18, 22))[0], 'bad')
        self.assertEqual(health.judge(check('🏛️ Congress trades'), [run(3.75, now=mon(19, 22))], mon(19, 22))[0], 'bad')

    def test_unreadable(self):
        self.assertEqual(health.judge(check('📈 Kalshi main scan'), None, NOW)[2], 'unreadable')


class Pieces(unittest.TestCase):
    def test_delivery_patterns(self):
        self.assertEqual(health.delivery_issues('leaderboard picture not sent: Discord 403 on upload'), ['Discord refused a message (403)'])
        self.assertEqual(health.delivery_issues('{"found": 3, "errors": []}'), [])
        self.assertTrue(health.delivery_issues('{"errors": ["timeout"]}'))
        frozen = '{"new_week": 0, "errors": [], "warnings": ["No saved standings found (the cache and the contest-data backup are both empty)."]}'
        self.assertEqual(health.delivery_issues(frozen), ['its saved standings are missing, so no polls are posted'])
        self.assertEqual(health.delivery_issues('{"new_week": 0, "errors": [], "warnings": []}'), [])
        self.assertTrue(health.delivery_issues("Discord {'type': 'whales', 'sent': False, 'reason': 'error_KeyError'}"))
        self.assertTrue(health.delivery_issues('[no webhook] would post: {}'))

    def test_test_steps_ignored(self):
        log = ('2026-12-01T04:37:22Z ##[group]Run python -m unittest\n2026-12-01T04:37:22Z Traceback (most recent call last)\n'
               '2026-12-01T04:38:00Z ##[group]Run python scan.py\n2026-12-01T04:38:01Z {"errors": []}')
        self.assertEqual(health.delivery_issues(health.strip_tests(log)), [])
        log2 = log.replace('{"errors": []}', 'Traceback (most recent call last)')
        self.assertEqual(health.delivery_issues(health.strip_tests(log2)), ['the script crashed (Python error)'])

    def test_credits(self):
        self.assertEqual(health.odds_credits('"remaining": 19129, x "remaining": 18990'), 18990)
        self.assertEqual(health.credits_row(1500, None)[0], 'bad')
        self.assertEqual(health.credits_row(3500, None)[0], 'warn')
        self.assertEqual(health.credits_row(19000, None)[0], 'ok')

    def test_token_expiry(self):
        h = FakeHttp(expiry='2026-12-08 00:00:00 -0600'); h.gh('/x')
        self.assertEqual(health.token_row(h, NOW)[0], 'warn')
        h = FakeHttp(expiry='2026-11-29 00:00:00 UTC'); h.gh('/x')
        self.assertEqual(health.token_row(h, NOW)[0], 'bad')
        h = FakeHttp(expiry='2027-11-29 00:00:00 UTC'); h.gh('/x')
        self.assertEqual(health.token_row(h, NOW)[0], 'ok')

    def test_minutes_counted_once_and_rounded_up(self):
        h, state = FakeHttp(), {}
        st, line = health.minutes_row(h, NOW, state, 2000)
        self.assertIn('14 of 2000', line)                     # 2 runs x ceil(6.02 min) = 14
        n = len([c for c in h.calls if c[1].endswith('/timing')])
        health.minutes_row(h, NOW, state, 2000)
        self.assertEqual(len([c for c in h.calls if c[1].endswith('/timing')]), n)   # cached

    def test_minutes_warn_on_pace(self):
        st, _ = health._minutes_line({'a': 1000}, dt.datetime(2026, 11, 10, tzinfo=UTC), 2000)
        self.assertEqual(st, 'warn')
        st, _ = health._minutes_line({'a': 1850}, dt.datetime(2026, 11, 28, tzinfo=UTC), 2000)
        self.assertEqual(st, 'bad')

    def test_service_down_needs_two_failures(self):
        h, state = FakeHttp(services_down={'ESPN'}), {}
        self.assertEqual(health.services_rows(h, state)[0], 'ok')
        st, line = health.services_rows(h, state)
        self.assertEqual(st, 'bad'); self.assertIn('ESPN', line)

    def test_discord_permissions(self):
        self.assertEqual(health.discord_row(FakeHttp(), 'tok')[0], 'ok')
        no_attach = sum(health.P[k] for k in (health.BOT_NEEDS | {'THREADS', 'SEND_THREADS'}) - {'ATTACH'})
        st, line = health.discord_row(FakeHttp(bot={'role_perms': no_attach}), 'tok')
        self.assertEqual(st, 'bad'); self.assertIn('attach files', line)
        st, line = health.discord_row(FakeHttp(bot={'missing': ['weekly-recap']}), 'tok')
        self.assertIn('#weekly-recap', line)

    def test_crunch_needs_threads_not_send(self):
        base = sum(health.P[k] for k in health.BOT_NEEDS)
        ow = [{'id': '1', 'allow': '0', 'deny': str(health.P['SEND'])}]
        eff = health.permissions(base, ow, '1', ['2'], '99')
        need = health.BOT_CHANNELS['crunch-time']
        self.assertEqual(sorted(n for n in need if not eff & health.P[n]), ['SEND_THREADS', 'THREADS'])
        eff = health.permissions(base | health.P['THREADS'] | health.P['SEND_THREADS'], ow, '1', ['2'], '99')
        self.assertFalse([n for n in need if not eff & health.P[n]])
        st, line = health.discord_row(FakeHttp(bot={'missing': ['weekly-recap']}), 'tok')
        self.assertIn('#weekly-recap', line)

    def test_channel_overwrite_denies(self):
        base = sum(health.P[k] for k in health.BOT_NEEDS)
        eff = health.permissions(base, [{'id': '1', 'allow': '0', 'deny': str(health.P['SEND'])}], '1', ['2'], '99')
        self.assertFalse(eff & health.P['SEND'])
        eff = health.permissions(base, [{'id': '1', 'allow': '0', 'deny': str(health.P['SEND'])},
                                        {'id': '2', 'allow': str(health.P['SEND']), 'deny': '0'}], '1', ['2'], '99')
        self.assertTrue(eff & health.P['SEND'])

    def test_kalshi_summary(self):
        text = health.kalshi_summary(FakeHttp())
        self.assertIn('ready for review', text); self.assertIn('steam-test', text)
        self.assertIn('Contents: Read', health.kalshi_summary(FakeHttp(contents=False)))


KALSHI_LOG = """2026-12-01T04:45:44Z Discord {'type': 'practice_board', 'sent': True, 'edited': True, 'test': 'v2-test'}
2026-12-01T04:45:44Z Discord {'type': 'practice_board', 'sent': False, 'reason': 'unchanged', 'test': 'steam-test'}
2026-12-01T04:45:44Z Discord {'type': 'practice_leaderboard', 'sent': True, 'edited': True}
2026-12-01T04:45:44Z Discord {'type': 'record_board', 'sent': False, 'reason': 'unchanged'}
2026-12-01T04:45:44Z Discord {'type': 'whale_board', 'sent': True, 'edited': True}
2026-12-01T04:45:44Z Discord {'type': 'pickem', 'sent': True, 'board': 'edited', 'games': 16}
"remaining": 19950"""


class PerformanceCenter(unittest.TestCase):
    def test_recap_channels_are_watched(self):
        # performance.py posts through the bot: the board flags a missing channel or a lost Send permission
        for n in ('daily-recap', 'weekly-performance'):
            self.assertIn(n, health.EXPECTED_CHANNELS)
            self.assertLessEqual({'VIEW', 'SEND', 'EMBED'}, health.BOT_CHANNELS[n])


class CloudAndQuiet(unittest.TestCase):
    def test_workers_healthy(self):
        st, line = health.cloud_row(FakeHttp(), {})
        self.assertEqual(st, 'ok')

    def test_worker_down_needs_two_failures(self):
        class Down(FakeHttp):
            def __call__(s, url, method='GET', body=None, **kw):
                if 'alpha-monitor' in url:
                    return None, b'', {}
                return FakeHttp.__call__(s, url, method, body, **kw)
        state = {}
        self.assertEqual(health.cloud_row(Down(), state)[0], 'ok')
        st, line = health.cloud_row(Down(), state)
        self.assertEqual(st, 'bad'); self.assertIn('Alpha monitor', line)
        self.assertEqual(health.cloud_row(FakeHttp(), state)[0], 'ok')

    def test_watchdog_stopped_is_bad(self):
        class Stale(FakeHttp):
            def __call__(s, url, method='GET', body=None, **kw):
                if 'scanner-health' in url:
                    return 200, json.dumps({'monitorFresh': False, 'lastScan': '2026-11-30T10:00:00Z'}).encode(), {}
                return FakeHttp.__call__(s, url, method, body, **kw)
        st, line = health.cloud_row(Stale(), {})
        self.assertEqual(st, 'bad'); self.assertIn('watchdog stopped', line)

    def test_channels_posting(self):
        self.assertEqual(health.quiet_row(FakeHttp(), 'b', NOW)[0], 'ok')

    def test_quiet_channel_warns(self):
        old = snowflake(NOW - dt.timedelta(hours=9))
        h = FakeHttp(bot={'last': {'x-feed': old, 'graduates': old, 'pump-calls': snowflake(NOW - dt.timedelta(days=5))}})
        st, line = health.quiet_row(h, 'b', NOW)
        self.assertEqual(st, 'warn'); self.assertIn('#x-feed', line)
        self.assertNotIn('graduates', line)            # 9 h is normal there
        self.assertNotIn('pump-calls', line)           # paused by the owner

    def test_missing_channel_skipped_and_no_token(self):
        self.assertEqual(health.quiet_row(FakeHttp(bot={'missing': ('x-feed',)}), 'b', NOW)[0], 'ok')
        self.assertEqual(health.quiet_row(FakeHttp(), '', NOW)[0], 'off')

    def busy(self, times, body=b'{"retry_after": 1.5}'):
        class Busy(FakeHttp):
            left = times
            def __call__(s, url, method='GET', body_=None, **kw):
                if url.endswith('/users/@me/guilds') and s.left:
                    s.left -= 1
                    return 429, body, {}
                return FakeHttp.__call__(s, url, method, body_, **kw)
        return Busy()

    def test_busy_discord_is_retried(self):
        waits = []
        self.assertEqual(health.quiet_row(self.busy(2), 'b', NOW, sleep=waits.append)[0], 'ok')
        self.assertEqual(waits, [1.75, 1.75])

    def test_discord_busy_for_long_gives_up(self):
        waits = []
        st, line = health.quiet_row(self.busy(99, b'<html>'), 'b', NOW, sleep=waits.append)
        self.assertEqual((st, len(waits)), ('warn', 3)); self.assertIn('429', line)
        waits.clear()
        health.quiet_row(self.busy(99, b'{"retry_after": 900}'), 'b', NOW, sleep=waits.append)
        self.assertEqual(max(waits), 10.25)            # never hangs on a long wait

    def test_snowflake_round_trip(self):
        t = dt.datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
        self.assertEqual(health.snowflake_time(snowflake(t)), t)


class Boards(unittest.TestCase):
    def test_all_updating(self):
        st = {}
        health.record_boards(st, health.strip_tests(KALSHI_LOG), NOW)
        status, line = health.boards_row(st, NOW)
        self.assertEqual(status, 'ok'); self.assertIn('leaderboard updated', line)

    def test_leaderboard_failure(self):
        st = {}
        health.record_boards(st, health.strip_tests(KALSHI_LOG), NOW - dt.timedelta(hours=3))
        bad = KALSHI_LOG.replace("'practice_leaderboard', 'sent': True, 'edited': True", "'practice_leaderboard', 'sent': False, 'reason': 'error_KeyError'")
        health.record_boards(st, health.strip_tests(bad), NOW)
        status, line = health.boards_row(st, NOW)
        self.assertEqual(status, 'bad'); self.assertIn('practice leaderboard not updating (error_KeyError)', line)

    def test_board_goes_stale(self):
        st = {}
        health.record_boards(st, health.strip_tests(KALSHI_LOG), NOW - dt.timedelta(hours=9))
        status, line = health.boards_row(st, NOW)
        self.assertEqual(status, 'bad'); self.assertIn('last updated 9.0 h ago', line)

    def test_board_missing_from_scan(self):
        st = {}
        health.record_boards(st, health.strip_tests(KALSHI_LOG.replace('whale_board', 'other')), NOW)
        self.assertIn('whale board missing', health.boards_row(st, NOW)[1])

    def test_practice_board_failure_names_test(self):
        st = {}
        bad = KALSHI_LOG.replace("'sent': True, 'edited': True, 'test': 'v2-test'", "'sent': False, 'reason': 'error_HTTPError', 'test': 'v2-test'")
        health.record_boards(st, health.strip_tests(bad), NOW)
        self.assertIn('error_HTTPError for v2-test', health.boards_row(st, NOW)[1])

    def test_deleted_channels_are_not_errors(self):
        st = {}
        log = KALSHI_LOG.replace("'practice_leaderboard', 'sent': True, 'edited': True", "'practice_leaderboard', 'sent': False, 'new_message': True, 'reason': 'channel_removed'")
        log = log.replace("'pickem', 'sent': True, 'board': 'edited'", "'pickem', 'sent': False, 'board': 'channel_removed'")
        health.record_boards(st, health.strip_tests(log), NOW)
        status, line = health.boards_row(st, NOW)
        self.assertEqual(status, 'ok'); self.assertIn("practice leaderboard and 🏈 NFL pick sheet channel deleted", line)
        health.record_boards(st, health.strip_tests(KALSHI_LOG), NOW)          # a new webhook: back to normal
        self.assertIn('leaderboard updated', health.boards_row(st, NOW)[1])

    def test_pick_sheet_unchanged_is_fine(self):
        st = {}
        log = KALSHI_LOG.replace("'pickem', 'sent': True, 'board': 'edited'", "'pickem', 'sent': False, 'board': 'unchanged'")
        health.record_boards(st, health.strip_tests(log), NOW)
        self.assertEqual(health.boards_row(st, NOW)[0], 'ok')
        log = KALSHI_LOG.replace("'pickem', 'sent': True, 'board': 'edited', 'games': 16", "'pickem', 'sent': False, 'reason': 'waiting_for_pinnacle'")
        health.record_boards(st, health.strip_tests(log), NOW)
        self.assertEqual(health.boards_row(st, NOW)[0], 'ok')
        log = KALSHI_LOG.replace("'pickem', 'sent': True, 'board': 'edited'", "'pickem', 'sent': False, 'board': 'HTTPError'")
        health.record_boards(st, health.strip_tests(log), NOW)
        self.assertIn('pick sheet not updating (HTTPError)', health.boards_row(st, NOW)[1])

    def test_audit_404s_ignored(self):
        self.assertEqual(health.delivery_issues(health.strip_tests('2026-12-01T05:31:40Z AUDIT_JSON {"x": "unavailable: Discord 404 on GET"}')), [])

    def test_main_reads_boards_from_kalshi_log(self):
        tmp = Path(tempfile.mkdtemp()) / 'h.json'
        health.main(now=NOW, env={'STARTER_TOKEN': 't'}, http=FakeHttp(logs={'unified-research.yml': KALSHI_LOG}), state_path=tmp)


class Main(unittest.TestCase):
    ENV = {'STARTER_TOKEN': 't', 'STATUS_WEBHOOK_URL': 'https://discord.com/api/webhooks/1/x', 'STATUS_PING_USER_ID': '42',
           'DISCORD_BOT_TOKEN': 'b'}

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / 'health.json'

    def go(self, http, now=NOW, env=None):
        health.main(now=now, env=env or self.ENV, http=http, state_path=self.tmp)
        return http

    def test_board_edit_alert_restart_recover(self):
        h = self.go(FakeHttp())
        self.assertEqual([p[0] for p in h.posts], ['POST'])                   # board only
        self.assertEqual(h.dispatched, [])
        h = self.go(FakeHttp(runs={'unified-research.yml': [run(9)]}))
        self.assertEqual(h.posts[0][0], 'PATCH')
        self.assertIn('Kalshi main scan', h.posts[1][2]['content']); self.assertIn('<@42>', h.posts[1][2]['content'])
        self.assertIn('restarted', h.posts[1][2]['content'])
        self.assertEqual(h.dispatched, ['unified-research.yml'])
        h = self.go(FakeHttp(runs={'unified-research.yml': [run(9)]}))
        self.assertEqual(len(h.posts), 1); self.assertEqual(h.dispatched, [])   # no repeat alert, no second restart
        h = self.go(FakeHttp())
        self.assertIn('Back to normal', h.posts[1][2]['content'])

    def test_failed_run_restarted_but_not_stuck(self):
        h = self.go(FakeHttp(runs={'free-games.yml': [run(0.5, conclusion='failure')],
                                   'unified-research.yml': [run(2, status='in_progress', conclusion=None)]}))
        self.assertEqual(h.dispatched, ['free-games.yml'])

    def test_restart_without_access_is_explained(self):
        class NoAccess(FakeHttp):
            def __call__(s, url, method='GET', body=None, **kw):
                if url.endswith('/dispatches'):
                    return 404, b'', {}
                return FakeHttp.__call__(s, url, method, body, **kw)
        h = self.go(NoAccess(runs={'free-games.yml': [run(5)]}))
        self.assertIn('needs access to free-game-alerts', h.posts[1][2]['content'])

    def test_restart_can_be_turned_off(self):
        env = dict(self.ENV, STATUS_AUTO_RESTART='off')
        h = self.go(FakeHttp(runs={'unified-research.yml': [run(9)]}), env=env)
        self.assertEqual(h.dispatched, [])

    def test_delivery_warning_from_log_read_once(self):
        r = run(0.2)
        h = self.go(FakeHttp(runs={'contest.yml': [r]}, logs={'contest.yml': 'picture not sent: Discord 403 on upload'}))
        alert = h.posts[1][2]['content']
        self.assertIn("Pick'em polls", alert); self.assertIn('403', alert)
        h = self.go(FakeHttp(runs={'contest.yml': [r]}, logs={'contest.yml': 'picture not sent: Discord 403 on upload'}))
        self.assertFalse([c for c in h.calls if '/logs' in c[1] and str(r['id']) in c[1]])   # same run: log not re-read

    def test_credits_read_from_kalshi_log(self):
        self.go(FakeHttp(logs={'unified-research.yml': 'x "remaining": 1500 y'}))
        self.assertEqual(json.loads(self.tmp.read_text())['credits']['remaining'], 1500)

    def test_no_webhook_posts_and_restarts_nothing(self):
        h = FakeHttp(runs={'unified-research.yml': [run(9)]})
        health.main(now=NOW, env={'STARTER_TOKEN': 't'}, http=h, state_path=self.tmp)
        self.assertEqual(h.posts, []); self.assertEqual(h.dispatched, [])

    def test_board_reposted_if_deleted(self):
        self.tmp.parent.mkdir(parents=True, exist_ok=True)
        self.tmp.write_text(json.dumps({'board_id': 'gone', 'bad': {}}))
        class Gone(FakeHttp):
            def __call__(s, url, method='GET', body=None, **kw):
                if method == 'PATCH':
                    s.posts.append((method, url, body)); return 404, b'', {}
                return FakeHttp.__call__(s, url, method, body, **kw)
        h = self.go(Gone())
        self.assertEqual([p[0] for p in h.posts[:2]], ['PATCH', 'POST'])

    def test_morning_briefing_once(self):
        morning = dt.datetime(2026, 11, 30, 8, 22, tzinfo=C)
        h = self.go(FakeHttp(), now=morning)
        brief = [p for p in h.posts if p[2].get('embeds') and p[2]['embeds'][0]['title'].startswith('☀️')]
        self.assertEqual(len(brief), 1)
        text = json.dumps(brief[0][2], ensure_ascii=False)
        self.assertIn('whale-test', text); self.assertIn('meme-radar #9', text); self.assertIn('Alerts', text)
        h = self.go(FakeHttp(), now=morning + dt.timedelta(hours=1))
        self.assertFalse([p for p in h.posts if p[2].get('embeds') and p[2]['embeds'][0]['title'].startswith('☀️')])

    def test_board_has_system_section(self):
        h = self.go(FakeHttp())
        emb = h.posts[0][2]['embeds'][0]
        self.assertIn('Scanners', emb['description'])
        sysv = emb['fields'][0]['value']
        for key in ('Token', 'GitHub minutes', 'Odds API', 'Kalshi boards', 'Outside services', 'Discord server'):
            self.assertIn(key, sysv)


if __name__ == '__main__':
    unittest.main()

class XFeedTests(unittest.TestCase):
    def snap(self, checked_min_ago=5, accounts=None):
        accounts = accounts if accounts is not None else [
            {'account': 'TyrelleAB', 'status': 'ok', 'feed': {'source': 'fxtwitter'}},
            {'account': 'elonmusk', 'status': 'ok', 'feed': {'source': 'nitter-mie'}}]
        t = NOW - dt.timedelta(minutes=checked_min_ago)
        return json.dumps({'lastSnapshot': {'checkedAt': iso(t), 'accounts': accounts}}).encode()

    def test_healthy(self):
        self.assertEqual(health.x_feed_row(lambda *a, **k: (200, self.snap(), {}), NOW)[0], 'warn')  # elonmusk on fallback
        ok = [{'account': 'a', 'status': 'ok', 'feed': {'source': 'fxtwitter'}}]
        self.assertEqual(health.x_feed_row(lambda *a, **k: (200, self.snap(accounts=ok), {}), NOW)[0], 'ok')

    def test_fallback_is_warning_and_named(self):
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(), {}), NOW)
        self.assertEqual(st, 'warn'); self.assertIn('@elonmusk on nitter-mie', line)

    def test_failed_account_is_bad(self):
        acc = [{'account': 'treysocial', 'status': 'feed_http_404', 'feed': {'source': None}}]
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(accounts=acc), {}), NOW)
        self.assertEqual(st, 'bad'); self.assertIn('@treysocial feed_http_404', line)

    def test_stale_snapshot_is_bad(self):
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(checked_min_ago=45), {}), NOW)
        self.assertEqual(st, 'bad'); self.assertIn('stopped scanning', line)

    def test_no_answer_is_warning(self):
        self.assertEqual(health.x_feed_row(lambda *a, **k: (None, b'', {}), NOW)[0], 'warn')

    def test_zero_accounts_is_warning(self):
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(accounts=[]), {}), NOW)
        self.assertEqual(st, 'warn'); self.assertIn('0 accounts', line)

    def test_last_hour_decides_when_present(self):
        def row(age=5, **hour):
            page = json.loads(self.snap(checked_min_ago=age, accounts=[])); page['intelligence'] = {'last1h': hour}
            return health.x_feed_row(lambda *a, **k: (200, json.dumps(page).encode(), {}), NOW)
        self.assertEqual(row(polls=1196, ok=866, sent=14, sendFail=0),
                         ('ok', '72% of 1196 account checks worked in the last hour, 14 posts sent'))
        self.assertEqual(row(polls=100, ok=40, sent=1, sendFail=0)[0], 'warn')
        self.assertEqual(row(polls=100, ok=90, sent=1, sendFail=2)[0], 'warn')
        self.assertEqual(row(polls=100, ok=5, sent=0, sendFail=0)[0], 'bad')
        self.assertEqual(row(polls=0, ok=0)[0], 'bad')
        self.assertEqual(row(age=45, polls=1196, ok=866)[0], 'bad')   # a stopped feed is still caught

    def test_unreadable_is_warning(self):
        self.assertEqual(health.x_feed_row(lambda *a, **k: (200, b'<html>', {}), NOW)[0], 'warn')

    def test_backoff_is_warning(self):
        acc = [{'account': 'a', 'status': 'feed_backoff'}] + [
            {'account': 'b%d' % i, 'status': 'ok', 'feed': {'source': 'fxtwitter'}} for i in range(5)]
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(accounts=acc), {}), NOW)
        self.assertEqual(st, 'warn'); self.assertIn('@a briefly rate-limited', line)

    def test_most_accounts_backoff_is_bad(self):
        acc = [{'account': 'a%d' % i, 'status': 'feed_backoff'} for i in range(3)] + [
            {'account': 'b', 'status': 'ok', 'feed': {'source': 'fxtwitter'}}]
        st, line = health.x_feed_row(lambda *a, **k: (200, self.snap(accounts=acc), {}), NOW)
        self.assertEqual(st, 'bad'); self.assertIn('3 of 4 waiting', line)

class Paused(unittest.TestCase):
    def setUp(self):
        health.PAUSED.update(SAVED_PAUSED)

    def tearDown(self):
        health.PAUSED.clear()

    def test_kalshi_on_hold(self):
        self.assertIn('Kalshi-Formula-6', health.PAUSED)
        self.assertTrue(health.kalshi_summary(None).startswith('Kalshi is on hold'))

    def test_minutes_off_while_kalshi_paused(self):
        bad = ('bad', '2018 of 2000 minutes used this month (on pace for ~2775). The Kalshi scans stop at 2000.')
        st, line = health.minutes_paused(bad)
        self.assertEqual(st, 'off')
        self.assertEqual(line, '2018 of 2000 minutes used this month (on pace for ~2775). Kalshi on hold (owner, Dec 20): no scans, no posts')
        self.assertEqual(health.minutes_paused(('ok', 'fine')), ('ok', 'fine'))
        health.PAUSED.clear()
        self.assertEqual(health.minutes_paused(bad), bad)   # not paused: still red
