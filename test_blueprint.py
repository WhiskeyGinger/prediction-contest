import unittest
import server_change as S

G = 'g1'


def chans():
    c = [{'id': cid, 'type': 0, 'name': 'old-%d' % i, 'parent_id': 'x', 'permission_overwrites': []}
         for i, (cid, _, _, _) in enumerate(S.BLUEPRINT_MOVES)]
    c += [{'id': k, 'type': 4, 'name': 'cat-' + k[-3:]} for k in (S.CAT_PREMIUM, S.CAT_PERFORMANCE, S.CAT_COMMUNITY, S.CAT_CRYPTO)]
    return c


class Blueprint(unittest.TestCase):
    def test_full_plan(self):
        steps = S.blueprint_plan(chans(), G)
        verbs = [s[0] for s in steps]
        self.assertEqual(verbs.count('patch'), 7)
        self.assertEqual(verbs.count('readonly'), 1)
        self.assertEqual(verbs.count('create'), 3)
        new = [s[2] for s in steps if s[0] == 'create']
        self.assertTrue(all(b['parent_id'] == S.CAT_PREMIUM and b['permission_overwrites'][0]['deny'] == str(S.SEND_BIT) for b in new))
        ro = next(s for s in steps if s[0] == 'readonly')
        self.assertEqual(ro[1], '1581334075837517985')

    def test_rerun_is_noop(self):
        c = chans()
        for cid, name, cat, ro in S.BLUEPRINT_MOVES:
            ch = next(x for x in c if x['id'] == cid)
            ch['name'] = name or ch['name']
            ch['parent_id'] = cat or ch['parent_id']
            if ro:
                ch['permission_overwrites'] = [{'id': G, 'allow': '0', 'deny': str(S.SEND_BIT)}]
        c += [{'id': 'n%d' % i, 'type': 0, 'name': n} for i, (n, _, _) in enumerate(S.BLUEPRINT_NEW)]
        self.assertEqual(S.blueprint_plan(c, G), [])

    def test_missing_channel_stops(self):
        with self.assertRaises(ValueError):
            S.blueprint_plan(chans()[1:], G)

    def test_readonly_keeps_other_bits(self):
        c = chans()
        ch = next(x for x in c if x['id'] == '1581334075837517985')
        ch['permission_overwrites'] = [{'id': G, 'allow': str(S.SEND_BIT | S.VIEW_BIT), 'deny': '0'}]
        ro = next(s for s in S.blueprint_plan(c, G) if s[0] == 'readonly')
        self.assertEqual(ro[2]['allow'], str(S.VIEW_BIT))
        self.assertEqual(ro[2]['deny'], str(S.SEND_BIT))

    def test_new_channels_are_core(self):
        for n in ('general', 'daily-recap', 'system-status', 'top-ranked-tokens', 'risk-alerts'):
            self.assertIn(n, S.CORE)


if __name__ == '__main__':
    unittest.main()
