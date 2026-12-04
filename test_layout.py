import unittest
import layout as L


def chans():
    out = []
    for cat_id, cat_name, chs in L.LAYOUT:
        if cat_id:
            out.append({'id': cat_id, 'name': 'OLD ' + cat_id[-3:], 'type': 4})
        for cid, name in chs:
            if not cid.startswith('NEW:'):
                out.append({'id': cid, 'name': name.split('┃')[-1], 'type': 0, 'parent_id': cat_id or '1575988410437337108'})
    return out


class Plan(unittest.TestCase):
    def test_plan_renames_moves_creates(self):
        steps = L.plan(chans())
        kinds = [s[0] for s in steps]
        self.assertIn(('create_category', '━━ 🎁 FREEBIES ━━'), steps)
        self.assertTrue(any(s[0] == 'create_channel' and s[2] == '📊┃dashboard' for s in steps))
        self.assertTrue(any(s == ('rename', '1575139777232244736', 'kalshi-picks', '📈┃kalshi-picks') for s in steps))
        self.assertTrue(any(s[0] == 'move' and s[1] == '1575707467101241384' for s in steps))   # free-games → FREEBIES
        self.assertNotIn('missing', kinds)

    def test_second_run_is_empty(self):
        done = []
        for cat_id, cat_name, chs in L.LAYOUT:
            cid = cat_id or 'newcat'
            done.append({'id': cid, 'name': cat_name, 'type': 4})
            for ch, name in chs:
                done.append({'id': 'dash' if ch.startswith('NEW:') else ch, 'name': name, 'type': 0, 'parent_id': cid})
        self.assertEqual(L.plan(done), [])

    def test_plan_mode_changes_nothing(self):
        calls = []
        def api(method, path, body=None):
            calls.append(method)
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if path.endswith('/channels'): return chans()
            return {}
        self.assertEqual(L.main(env={'DISCORD_BOT_TOKEN': 't'}, api=api), 0)
        self.assertEqual(set(calls), {'GET'})

    def test_apply_needs_manage_channels(self):
        calls = []
        def api(method, path, body=None):
            calls.append(method)
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if path.endswith('/channels'): return chans()
            if path == '/users/@me': return {'id': 'b'}
            if '/members/' in path: return {'roles': ['r']}
            if path.endswith('/roles'): return [{'id': 'g', 'permissions': '0'}, {'id': 'r', 'permissions': str(1 << 11), 'managed': True}]
            return {}
        self.assertEqual(L.main(env={'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply'}, api=api), 1)
        self.assertEqual(set(calls), {'GET'})

    def test_apply_runs(self):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if method == 'GET' and path.endswith('/channels'): return chans()
            if path == '/users/@me': return {'id': 'b'}
            if '/members/' in path: return {'roles': ['r']}
            if path.endswith('/roles'): return [{'id': 'g', 'permissions': '0'}, {'id': 'r', 'permissions': str(1 << 4), 'managed': True}]
            if method == 'POST': return {'id': 'new%d' % len(calls)}
            return {}
        self.assertEqual(L.main(env={'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply'}, api=api), 0)
        order = [c for c in calls if c[0] == 'PATCH' and c[1] == '/guilds/g/channels'][0][2]
        self.assertEqual(order[0], {'id': '1575982243640250368', 'position': 0})
        dash = [c for c in calls if c[0] == 'POST' and c[2].get('name') == '📊┃dashboard'][0][2]
        self.assertEqual(dash['permission_overwrites'][0]['deny'], str(L.SEND))


class Lab(unittest.TestCase):
    def priv(self, cid, name, parent='p1'):
        return {'id': cid, 'name': name, 'type': 0, 'parent_id': parent,
                'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)}]}

    def test_lab_name(self):
        self.assertEqual(L.lab_name('🪤-resting-orders'), '🪤┃resting-orders')
        self.assertEqual(L.lab_name('🩺┃system-status'), '🩺┃system-status')
        self.assertEqual(L.lab_name('meme-radar'), 'meme-radar')

    def test_private_channels_go_to_lab_public_extras_stay(self):
        cs = chans() + [self.priv('x1', '🪤-resting-orders'), self.priv('x2', 'system-status'),
                        {'id': 'x3', 'name': 'random-public', 'type': 0, 'parent_id': 'p1', 'permission_overwrites': []}]
        lay = L.full_layout(cs, 'g')
        self.assertEqual(lay[-1][1], L.LAB)
        self.assertEqual(sorted(lay[-1][2]), [('x1', '🪤┃resting-orders'), ('x2', 'system-status')])
        steps = L.plan(cs, lay)
        self.assertIn(('create_category', L.LAB), steps)
        self.assertIn(('rename', 'x1', '🪤-resting-orders', '🪤┃resting-orders'), steps)
        self.assertFalse(any(s[1] == 'x3' for s in steps if len(s) > 1))

    def test_no_private_channels_no_lab(self):
        self.assertNotIn(L.LAB, [c[1] for c in L.full_layout(chans(), 'g')])

    def test_apply_makes_lab_private_and_graduates_hook(self):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if method == 'GET' and path.endswith('/channels'): return chans() + [self.priv('x1', '🪤-resting-orders')]
            if path == '/users/@me': return {'id': 'b'}
            if '/members/' in path: return {'roles': ['r']}
            if path.endswith('/roles'): return [{'id': 'g', 'permissions': '0'}, {'id': 'r', 'permissions': str(8), 'managed': True}]
            if path.endswith('/webhooks') and method == 'GET': return []
            if path.endswith('/webhooks'): return {'id': 'h', 'token': 'secret'}
            if method == 'POST': return {'id': 'new%d' % len(calls)}
            return {}
        self.assertEqual(L.main(env={'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply', 'OWNER_ID': 'u'}, api=api), 0)
        lab = [c for c in calls if c[0] == 'POST' and (c[2] or {}).get('name') == L.LAB][0][2]
        self.assertEqual(lab['permission_overwrites'][0], {'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)})
        grad = [c for c in calls if c[0] == 'POST' and (c[2] or {}).get('name') == '🎓┃graduates'][0][2]
        self.assertEqual(grad['permission_overwrites'][0]['deny'], str(L.SEND))
        dm = [c for c in calls if c[0] == 'POST' and c[1].startswith('/channels/') and c[1].endswith('/messages')]
        self.assertEqual(len(dm), 1)
        self.assertIn('DISCORD_GRADUATES_WEBHOOK', dm[0][2]['content'])


if __name__ == '__main__':
    unittest.main()
