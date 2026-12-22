import json
import os
import tempfile
import unittest

import founders as F

D, OPEN, SHUT = F.DAY, {'open': True, 'rejoin_days': 30}, {'open': False, 'rejoin_days': 30}


def m(i, bot=False):
    return {'user': {'id': str(i), 'username': 'u%s' % i, 'bot': bot}, 'roles': []}


class Api:
    def __init__(self, roles=None, fail=()):
        self.roles = roles or [{'id': '7', 'name': F.PREMIUM, 'permissions': '0'}]
        self.writes, self.fail = [], set(fail)

    def __call__(self, method, path, body=None):
        if method == 'GET':
            return self.roles
        if method == 'POST':
            self.roles.append(dict(body, id='8'))
            self.writes.append((method, body['name'], body['permissions']))
            return self.roles[-1]
        uid = path.split('/')[4]
        if uid in self.fail:
            raise RuntimeError('Discord 403')
        self.writes.append((method, uid, path.split('/')[-1]))


class Founders(unittest.TestCase):
    def go(self, api, members, state, now, cfg):
        return F.sync(api, 'g', members, state, now, 'owner', cfg, lambda *a: None) if members is not None else None

    def test_switched_off_does_nothing(self):
        self.assertIn(F.settings()['open'], (True, False))
        a, s = Api(), {}
        self.assertEqual((self.go(a, [m(1)], s, D, SHUT), a.writes, s), ([], [], {}))

    def test_open_gives_everyone_both_roles_once_but_not_bots_or_gated_accounts(self):
        a, s = Api(), {'guard': {'newcomers': {'3': 1}}}
        lines = self.go(a, [m(1), m(2, bot=True), m(3)], s, D, OPEN)
        self.assertEqual(len(lines), 1)
        self.assertEqual([w for w in a.writes if w[0] == 'PUT'], [('PUT', '1', '7'), ('PUT', '1', '8')])
        self.assertIn(('POST', F.FOUNDER, '0'), a.writes)
        a.writes = []
        self.assertEqual((self.go(a, [m(1), m(3)], s, D + 1, OPEN), a.writes), ([], []))   # removed by hand = stays removed
        s['guard']['newcomers'] = {}
        self.assertEqual(len(self.go(a, [m(1), m(3)], s, 2 * D, OPEN)), 1)                 # gate lifted

    def test_start_charging_keeps_founders_and_adds_nobody(self):
        a, s = Api(), {}
        self.go(a, [m(1)], s, D, OPEN)
        a.writes = []
        self.go(a, [m(1), m(2)], s, 2 * D, SHUT)
        self.assertEqual((list(s['founders']), a.writes), (['1'], []))

    def test_leaving_holds_the_spot_30_days(self):
        for away, back in ((30, True), (31, False)):
            a, s = Api(), {}
            self.go(a, [m(1), m(2)], s, D, OPEN)
            self.go(a, [m(2)], s, 2 * D, SHUT)
            a.writes = []
            self.go(a, [m(1), m(2)], s, (2 + away) * D, SHUT)
            self.assertEqual(('1' in s['founders'], bool(a.writes)), (back, back), away)

    def test_a_full_member_page_never_marks_people_as_gone(self):
        s = {'founders': {'5000': {'at': 1, 'given': True, 'left': None}}}
        self.go(Api(), [m(i) for i in range(1, 1001)], s, D, SHUT)
        self.assertIsNone(s['founders']['5000']['left'])

    def test_failed_role_is_retried_and_big_lists_are_paced(self):
        a, s = Api(fail=['1']), {}
        self.assertEqual(self.go(a, [m(1)], s, D, OPEN), [])
        a.fail = set()
        self.assertEqual(len(self.go(a, [m(1)], s, D + 1, OPEN)), 1)
        self.assertEqual(len(self.go(Api(), [m(i) for i in range(1, 30)], {}, D, OPEN)), F.PER_TICK)

    def test_refuses_a_premium_role_with_powers(self):
        a = Api([{'id': '7', 'name': F.PREMIUM, 'permissions': '8'}])
        with self.assertRaises(RuntimeError):
            self.go(a, [m(1)], {}, D, OPEN)
        self.assertEqual(a.writes, [])

    def test_broken_switch_file_means_closed(self):
        for text in ('', '[]', '{"open": "yes"}', '{"open": 1}'):
            with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
                f.write(text)
            self.assertIs(F.settings(f.name)['open'], False, text)
            os.unlink(f.name)
        self.assertIs(F.settings('/nope')['open'], False)


class Launch(unittest.TestCase):
    def test_announcement_waits_for_the_switch_and_goes_out_once(self):
        import whisk3y_layout as W
        sent = []
        api = lambda method, path, body=None: sent if method == 'GET' else sent.append(body)
        chans = [{'id': '1', 'type': 0, 'name': 'announcements'}]
        old = F.settings
        try:
            F.settings = lambda *a: SHUT
            self.assertEqual((W.announce(api, 'g', chans, 'apply'), sent), (1, []))
            self.assertIn('not open yet', W.guide_body('upgrade-to-premium', W.FREE, {})['embeds'][0]['description'])
            F.settings = lambda *a: OPEN
            W.announce(api, 'g', chans, 'apply'); W.announce(api, 'g', chans, 'apply')
            self.assertEqual(len(sent), 1)
            self.assertIn('free right now', W.guide_body('upgrade-to-premium', W.FREE, {})['embeds'][0]['description'])
        finally:
            F.settings = old


if __name__ == '__main__':
    unittest.main()
