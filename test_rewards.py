import unittest
import contest
import rewards as R


def state():
    s = {'weeks': {}, 'players': {}, 'polls': {}, 'channel': 'c'}
    for i, k in enumerate(['w11', 'w12', 'w13']):
        s['weeks'][k] = {'label': 'NFL Week %d' % (11 + i), 'posted': '2026-11-%02d' % (10 + 7 * i), 'leaderboard': k != 'w13'}
    s['players'] = {
        'a': {'name': 'A', 'points': 20, 'picks': 30, 'weeks': {'w11': 7, 'w12': 6, 'w13': 7}},
        'b': {'name': 'B', 'points': 18, 'picks': 30, 'weeks': {'w11': 6, 'w12': 7, 'w13': 5}},
        'c': {'name': 'C', 'points': 9, 'picks': 30, 'weeks': {'w11': 2, 'w12': 3, 'w13': 4}},
        'd': {'name': 'D', 'points': 9, 'picks': 10, 'weeks': {'w13': 7}},
    }
    return s


class FakeApi:
    def __init__(self):
        self.calls, self.roles = [], [{'id': 'g', 'name': '@everyone'}]

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == 'GET' and path.endswith('/roles'):
            return list(self.roles)
        if method == 'POST' and path.endswith('/roles'):
            r = dict(body, id='r%d' % len(self.roles)); self.roles.append(r); return r
        if method == 'PATCH' and '/roles/' in path:
            rid = path.rsplit('/', 1)[1]
            for r in self.roles:
                if r['id'] == rid: r.update(body)
        return {}


class Rewards(unittest.TestCase):
    def test_who_gets_what(self):
        s = state()
        self.assertEqual(R.winners(s, 'w13'), {'a', 'd'})
        self.assertEqual(R.podium(s), {'gold': {'a'}, 'silver': {'b'}, 'bronze': {'c', 'd'}})
        self.assertEqual(R.hot_streak(s, 'w13'), {'a'})          # above average all 3 weeks; d only played one

    def test_apply_creates_roles_and_moves_them(self):
        s, api = state(), FakeApi()
        rep = R.apply(api, s, 'w13', 'g')
        self.assertEqual(rep, {'champ': 2, 'streak': 1, 'gold': 1, 'silver': 1, 'bronze': 2})
        names = {r['name'] for r in api.roles}
        self.assertIn('🏆 Week 13 Champ', names); self.assertIn('🔥 Hot Streak', names)
        gives = [c for c in api.calls if c[0] == 'PUT']
        self.assertEqual(len(gives), 7)
        # next week: champ role renamed and moved, nobody re-given what they already hold
        s['weeks']['w13']['leaderboard'] = True
        s['weeks']['w14'] = {'label': 'NFL Week 14', 'posted': '2026-12-01'}
        s['players']['b']['weeks']['w14'] = 9; s['players']['b']['points'] += 9
        api.calls.clear()
        R.apply(api, s, 'w14', 'g')
        self.assertIn('🏆 Week 14 Champ', {r['name'] for r in api.roles})
        removes = {(c[1].split('/')[4], c[1].split('/')[-1]) for c in api.calls if c[0] == 'DELETE'}
        champ = s['reward_roles']['champ']
        self.assertIn(('a', champ), removes); self.assertIn(('d', champ), removes)
        self.assertEqual(s['reward_holders']['gold'], ['b'])

    def test_announce(self):
        s, api = state(), FakeApi()
        R.apply(api, s, 'w13', 'g')
        line = R.announce(s, 'w13')
        self.assertIn('Week 13 Champ: <@a>, <@d>', line); self.assertIn('Hot Streak: <@a>', line)

    def test_role_failure_never_blocks_results(self):
        s = state()
        s['polls'] = {'p': {'week': 'w13', 'scored': True, 'title': 'X @ Y', 'winner': 'Y'}}
        posts = []
        def api(method, path, body=None):
            if path.startswith('/channels/') and method == 'GET': return {'guild_id': 'g'}
            if path.endswith('/roles'): raise RuntimeError('Discord 403 on GET roles')
            if method == 'POST': posts.append(body)
            return {}
        old = contest.REWARDS; contest.REWARDS = True
        try:
            self.assertEqual(contest.post_leaderboards(api, s), 1)
        finally:
            contest.REWARDS = old
        self.assertEqual(len(posts), 1)


if __name__ == '__main__':
    unittest.main()
