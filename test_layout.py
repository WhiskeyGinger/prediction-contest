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


if __name__ == '__main__':
    unittest.main()
