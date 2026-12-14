import datetime as dt, unittest
import performance as P

UTC = dt.timezone.utc
K = [{'src': 'kalshi', 'at': '2026-12-13T15:00:00+00:00', 'closed': '2026-12-13T22:00:00+00:00', 'what': 'A', 'result': 'won', 'pnl': 8.5, 'cost': 9.5, 'kind': 'lines', 'version': 'v2', 'group': '', 'detail': ''},
     {'src': 'kalshi', 'at': '2026-12-12T15:00:00+00:00', 'closed': '2026-12-13T23:00:00+00:00', 'what': 'B', 'result': 'lost', 'pnl': -9.7, 'cost': 9.7, 'kind': 'lines', 'version': 'v2', 'group': '', 'detail': ''}]
M = [{'src': 'meme', 'at': '2026-12-13T16:00:00+00:00', 'closed': '2026-12-13T17:00:00+00:00', 'what': '$CATE', 'result': 'won', 'pnl': 4.31, 'cost': 10, 'version': 'v2', 'group': '', 'detail': ''}]
INS = {'alerts': [{'posted': '2026-12-13', 'ticker': 'NE', 'detail': '$35.9M', 'who': '10% owner'}, {'posted': '2026-12-13', 'ticker': 'X', 'detail': '$288K', 'who': 'Director'}]}


class Api:
    def __init__(self, msgs=()):
        self.calls = []; self.msgs = list(msgs)
    def __call__(self, m, path, body=None):
        self.calls.append((m, path, body))
        if path.endswith('/channels'):
            return [{'id': 'd', 'type': 0, 'name': 'daily-recap'}, {'id': 'w', 'type': 0, 'name': 'weekly-performance'}]
        if '/messages?' in path:
            return self.msgs
        return {}


class Performance(unittest.TestCase):
    NIGHT = dt.datetime(2026, 12, 14, 3, 30, tzinfo=UTC)     # Sunday Dec 13, 9:30 PM Central

    def test_daily_numbers(self):
        e = P.daily(K, M, INS, {'alerts': []}, dt.date(2026, 12, 13))
        f = {x['name']: x['value'] for x in e['fields']}
        self.assertIn('1–1 (50% won) · −$1.20', f['📈 Kalshi picks']); self.assertIn('1 new pick today', f['📈 Kalshi picks'])
        self.assertIn('Best: $CATE +$4.31', f['🎓 Meme coin graduates'])
        self.assertIn('**NE** $35.9M', f['💼 Smart money']); self.assertEqual(e['title'], '📅 Daily recap · Sun Dec 13')

    def test_weekly_title_and_fields(self):
        e = P.weekly(K, M, INS, {'alerts': []}, dt.date(2026, 12, 13))
        self.assertEqual(e['title'], '📊 Weekly performance · Dec 7–Dec 13')
        self.assertTrue(all(len(x['value']) <= 1024 for x in e['fields']))

    def test_due_times(self):
        self.assertEqual(P.due(self.NIGHT), ['daily', 'weekly'])
        self.assertEqual(P.due(dt.datetime(2026, 12, 14, 18, 0, tzinfo=UTC)), [])          # Monday noon
        self.assertEqual(P.due(dt.datetime(2026, 12, 15, 4, 0, tzinfo=UTC)), ['daily'])    # Monday 10 PM

    def test_posts_once(self):
        api = Api(); P.run(api, 'g', (K, M, INS, None), self.NIGHT, 'auto', lambda *a: None)
        posted = [c[1] for c in api.calls if c[0] == 'POST']
        self.assertEqual(posted, ['/channels/d/messages', '/channels/w/messages'])
        title = [c[2]['embeds'][0]['title'] for c in api.calls if c[0] == 'POST'][0]
        api2 = Api(msgs=[{'embeds': [{'title': title}]}]); P.run(api2, 'g', (K, M, INS, None), self.NIGHT, 'daily', lambda *a: None)
        self.assertFalse([c for c in api2.calls if c[0] == 'POST'])

    def test_preview_sends_nothing(self):
        api = Api(); out = []
        P.run(api, 'g', (K, M, INS, None), self.NIGHT, 'preview', out.append)
        self.assertFalse(api.calls); self.assertEqual(len(out), 2)

    def test_dollars(self):
        self.assertEqual(P.dollars('$3.2M'), 3.2e6); self.assertEqual(P.dollars('$15,001 - $50,000'), 15001); self.assertEqual(P.dollars(''), 0)


if __name__ == '__main__':
    unittest.main()
