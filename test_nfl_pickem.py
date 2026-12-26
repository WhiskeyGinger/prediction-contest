import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import nfl_pickem as P

UTC = dt.timezone.utc


def ev(i, date, home, away, ml=None, spread=None, ou=None, done=False, hs=None, as_=None):
    odds = {}
    if ml:
        odds['moneyline'] = {'home': {'close': {'odds': ml[0]}}, 'away': {'close': {'odds': ml[1]}}}
    if spread is not None:
        odds['spread'] = spread
    if ou is not None:
        odds['overUnder'] = ou
    return {'id': i, 'date': date, 'competitions': [{'competitors': [
        {'homeAway': 'home', 'score': str(hs if hs is not None else 0), 'team': {'displayName': home}},
        {'homeAway': 'away', 'score': str(as_ if as_ is not None else 0), 'team': {'displayName': away}}],
        'status': {'type': {'completed': done}}, 'odds': [odds] if odds else []}]}


def board(events, week=16):
    return {'season': {'year': 2026, 'type': 2}, 'week': {'number': week}, 'events': events}


class FakeApi:
    def __init__(self):
        self.calls = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me/guilds':
            return 200, [{'id': 'g'}]
        if path == '/guilds/g/channels':
            return 200, [{'id': '77', 'type': 0, 'name': 'my-teams'}, {'id': '88', 'type': 0, 'name': 'general'}]
        if method == 'POST':
            return 200, {'id': 'm%d' % len(self.calls)}
        return 200, {}


WEEK = board([ev('1', '2026-12-24T01:15Z', 'Buffalo Bills', 'Chicago Bears', ml=('-176', '+148'), ou=56.5),
              ev('2', '2026-12-27T18:00Z', 'New York Jets', 'Miami Dolphins', spread=3.5, ou=40.0),
              ev('3', '2026-12-29T01:15Z', 'Kansas City Chiefs', 'Denver Broncos', ou=44.5)])


class Odds(unittest.TestCase):
    def test_moneyline_no_vig_and_spread_fallback(self):
        p, how = P.home_chance({'moneyline': {'home': {'close': {'odds': '-176'}}, 'away': {'close': {'odds': '+148'}}}})
        self.assertEqual(how, 'moneyline'); self.assertAlmostEqual(p, 0.613, places=2)
        p, how = P.home_chance({'spread': 3.5})          # home is a 3.5-point underdog
        self.assertEqual(how, 'spread'); self.assertLess(p, 0.5)
        self.assertEqual(P.home_chance({}), (None, None))
        self.assertEqual(P.american('EVEN'), 0.5); self.assertIsNone(P.american('x'))

    def test_city_names(self):
        self.assertEqual(P.city('New York Jets'), 'NY Jets'); self.assertEqual(P.city('Kansas City Chiefs'), 'Kansas City')


class Run(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(); self.state = Path(self.dir) / 's.json'

    def go(self, now, b=WEEK, api=None, mode='run', extra=None):
        api = api or FakeApi(); logs = []
        fetch = lambda url: (extra or {}).get(url, b)
        P.run({'MODE': mode, 'OWNER_ID': '5'}, now=now, fetch=fetch, api=api, state_path=self.state, log=logs.append)
        return api, logs

    def test_not_before_tuesday_10am(self):
        api, logs = self.go(dt.datetime(2026, 12, 22, 15, 0, tzinfo=UTC))   # Tuesday 9 AM Central
        self.assertFalse([c for c in api.calls if c[0] == 'POST'])

    def test_posts_sheet_in_personal_channel_then_edits_only_on_change(self):
        now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC)                  # Tuesday 11 AM Central
        api, _ = self.go(now)
        posts = [c for c in api.calls if c[0] == 'POST']
        self.assertEqual(len(posts), 1); self.assertEqual(posts[0][1], '/channels/77/messages')
        e = posts[0][2]['embeds'][0]; txt = json.dumps(e)
        self.assertIn('**Buffalo**', txt); self.assertIn('**Miami**', txt); self.assertIn('no line yet', txt)
        self.assertIn('**45 points**', txt)  # tiebreaker = last game's total, rounded
        self.assertEqual(posts[0][2]['content'], '<@5>')
        api2, logs = self.go(now + dt.timedelta(hours=1))
        self.assertIn('Sheet unchanged', logs)

    def test_flip_alert_and_frozen_at_kickoff(self):
        now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC); self.go(now)
        flipped = board([ev('1', '2026-12-24T01:15Z', 'Buffalo Bills', 'Chicago Bears', ml=('+150', '-170'), ou=56.5)] + WEEK['events'][1:])
        api, _ = self.go(now + dt.timedelta(hours=2), b=flipped)
        titles = [c[2]['embeds'][0]['title'] for c in api.calls if c[0] == 'POST' and c[2] and 'embeds' in c[2]]
        self.assertIn('🔄 Pick change', titles)
        self.assertTrue(any(c[0] == 'PATCH' for c in api.calls))
        after = board([ev('1', '2026-12-24T01:15Z', 'Buffalo Bills', 'Chicago Bears', ml=('-300', '+250'), ou=56.5)] + WEEK['events'][1:])
        api, _ = self.go(dt.datetime(2026, 12, 24, 2, 0, tzinfo=UTC), b=after)    # after kickoff: no new flip
        self.assertFalse([c for c in api.calls if c[0] == 'POST' and 'Pick change' in json.dumps(c[2])])

    def test_results_when_next_week_starts(self):
        now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC); self.go(now)
        final = board([ev('1', '2026-12-24T01:15Z', 'Buffalo Bills', 'Chicago Bears', done=True, hs=27, as_=20),
                       ev('2', '2026-12-27T18:00Z', 'New York Jets', 'Miami Dolphins', done=True, hs=24, as_=17),
                       ev('3', '2026-12-29T01:15Z', 'Kansas City Chiefs', 'Denver Broncos', done=True, hs=20, as_=21)])
        nxt = board([ev('9', '2027-01-04T18:00Z', 'Green Bay Packers', 'Detroit Lions', ml=('-120', '+100'), ou=48)], week=17)
        url = P.API + '?seasontype=2&week=16&dates=2026'
        api, _ = self.go(dt.datetime(2026, 12, 29, 17, 0, tzinfo=UTC), b=nxt, extra={url: final})
        res = [c for c in api.calls if c[0] == 'POST' and 'results' in json.dumps(c[2])]
        self.assertEqual(len(res), 1); self.assertIn('**1 of 2** right', json.dumps(res[0][2], ensure_ascii=False))

    def test_preview_posts_nothing(self):
        api, logs = self.go(dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC), mode='preview')
        self.assertEqual(api.calls, []); self.assertTrue(logs)



class BusyDiscord(unittest.TestCase):
    """2026-12-22: the :37 runs went red with 'No #my-teams channel' when Discord answered 429 while other bots ran."""
    def _opener(self, codes):
        import io, urllib.error
        seen = []

        class Resp(io.BytesIO):
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def opener(req, timeout=None):
            seen.append(req.full_url)
            code = codes.pop(0) if codes else 200
            if code != 200:
                raise urllib.error.HTTPError(req.full_url, code, 'busy', {'Retry-After': '0.5'}, None)
            return Resp(b'[{"id": "g"}]')
        return opener, seen

    def test_retries_429_then_succeeds(self):
        opener, seen = self._opener([429, 503])
        waits = []
        bot = P.Bot('t', opener=opener, sleep=waits.append)
        self.assertEqual(bot('GET', '/users/@me/guilds'), (200, [{'id': 'g'}]))
        self.assertEqual(len(seen), 3); self.assertEqual(waits, [0.5, 0.5])

    def test_gives_up_after_three_and_404_is_not_retried(self):
        opener, seen = self._opener([429, 429, 429, 429])
        bot = P.Bot('t', opener=opener, sleep=lambda s: None)
        self.assertEqual(bot('GET', '/x'), (429, None)); self.assertEqual(len(seen), 3)
        opener, seen = self._opener([404])
        bot = P.Bot('t', opener=opener, sleep=lambda s: None)
        self.assertEqual(bot('GET', '/x'), (404, None)); self.assertEqual(len(seen), 1)

    def test_channel_id_is_remembered_so_busy_server_list_does_not_go_red(self):
        d = tempfile.mkdtemp(); state = Path(d) / 's.json'
        now = dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC)
        api = FakeApi(); fetch = lambda url: WEEK
        self.assertEqual(P.run({'MODE': 'run'}, now=now, fetch=fetch, api=api, state_path=state, log=lambda m: None), 0)
        flipped = board([ev('1', '2026-12-24T01:15Z', 'Buffalo Bills', 'Chicago Bears', ml=('+150', '-170'), ou=56.5)] + WEEK['events'][1:])

        class Busy(FakeApi):
            def __call__(self, method, path, body=None):
                if path.startswith('/users') or path.startswith('/guilds'):
                    self.calls.append((method, path, body)); return 429, None
                return FakeApi.__call__(self, method, path, body)
        busy = Busy()
        self.assertEqual(P.run({'MODE': 'run'}, now=now + dt.timedelta(hours=2), fetch=lambda u: flipped, api=busy, state_path=state, log=lambda m: None), 0)
        self.assertFalse([c for c in busy.calls if c[1].startswith('/users')])
        self.assertTrue([c for c in busy.calls if c[1] == '/channels/77/messages'])

    def test_refused_channel_is_forgotten(self):
        d = tempfile.mkdtemp(); state = Path(d) / 's.json'
        state.write_text(json.dumps({'channel': {'name': 'my-teams', 'id': '99'}}))

        class Gone(FakeApi):
            def __call__(self, method, path, body=None):
                if path.startswith('/channels/99'):
                    self.calls.append((method, path, body)); return 404, None
                return FakeApi.__call__(self, method, path, body)
        P.run({'MODE': 'run'}, now=dt.datetime(2026, 12, 22, 17, 0, tzinfo=UTC), fetch=lambda u: WEEK, api=Gone(), state_path=state, log=lambda m: None)
        self.assertNotIn('channel', json.loads(state.read_text()))
        api = FakeApi()
        P.run({'MODE': 'run'}, now=dt.datetime(2026, 12, 22, 18, 0, tzinfo=UTC), fetch=lambda u: WEEK, api=api, state_path=state, log=lambda m: None)
        self.assertEqual(json.loads(state.read_text())['channel'], {'name': 'my-teams', 'id': '77'})

    def test_find_channel_logs_when_discord_is_down(self):
        logs = []
        self.assertIsNone(P.find_channel(lambda m, p, b=None: (429, None), 'my-teams', logs.append))
        self.assertIn('HTTP 429', logs[0])

if __name__ == '__main__':
    unittest.main()
