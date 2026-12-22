import unittest
import layout as L


def chans():
    out = []
    for cat_id, cat_name, chs in L.LAYOUT:
        if cat_id:
            out.append({'id': cat_id, 'name': 'OLD ' + cat_id[-3:], 'type': 4})
        for cid, name in chs:
            if not cid.startswith('NEW:'):
                out.append({'id': cid.replace(':', ''), 'name': name.split('┃')[-1], 'type': 0, 'parent_id': cat_id or '1575988410437337108'})
    return out


class Plan(unittest.TestCase):
    def test_plan_renames_moves_creates(self):
        steps = L.plan(chans())
        kinds = [s[0] for s in steps]
        self.assertIn(('create_category', 'FREEBIES'), steps)
        self.assertTrue(any(s[0] == 'create_channel' and s[2] == 'dashboard' for s in steps))
        self.assertFalse(any(s[0] == 'rename' and s[1] == '1575139777232244736' for s in steps))   # already plain (no emojis)
        self.assertTrue(any(s == ('rename', '1575982243640250368', 'OLD 368', 'START HERE') for s in steps))
        self.assertTrue(any(s[0] == 'move' and s[1] == '1575707467101241384' for s in steps))   # free-games → FREEBIES
        self.assertNotIn('missing', kinds)

    def test_second_run_is_empty(self):
        done = []
        for cat_id, cat_name, chs in L.LAYOUT:
            cid = cat_id or 'newcat'
            done.append({'id': cid, 'name': cat_name, 'type': 4})
            for ch, name in chs:
                done.append({'id': ch.replace(':', '') if ':' in ch else ch, 'name': name, 'type': 0, 'parent_id': cid})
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
        dash = [c for c in calls if c[0] == 'POST' and c[2].get('name') == 'dashboard'][0][2]
        self.assertEqual(dash['permission_overwrites'][0]['deny'], str(L.SEND))


class ProvenCreators(unittest.TestCase):
    CRYPTO = '1581329047047114832'   # 🧠 ON-CHAIN INTELLIGENCE since Blueprint V2 (Dec 13)

    def guild(self, own_lock):
        lab = {'id': '1576703359526637709', 'name': L.LAB, 'type': 4,
               'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)}]}
        pc = {'id': 'pc', 'name': '🏅┃proven-creators', 'type': 0, 'parent_id': lab['id'],
              'permission_overwrites': lab['permission_overwrites'] if own_lock else []}
        crypto = {'id': self.CRYPTO, 'name': '🧠 ON-CHAIN INTELLIGENCE', 'type': 4}
        return [lab, pc, crypto]

    def test_moves_into_crypto_not_lab(self):
        g = self.guild(True)
        lay = L.full_layout(g, 'g')
        crypto = next(chs for _, n, chs in lay if 'ON-CHAIN' in n)
        self.assertIn(('NAME:proven-creators', 'proven-creators'), crypto)
        self.assertFalse(any('proven' in n for _, sec, chs in lay if sec == L.LAB for _, n in chs))
        steps = L.plan(g, lay, 'g')
        self.assertIn(('move', 'pc', 'proven-creators', self.CRYPTO), steps)
        self.assertFalse(any(s[0] == 'keep_private' for s in steps))   # already locked on its own

    def test_private_channel_never_locked_public(self):
        # 2026-12-21: the owner hid proven-creators again. A lock gives @everyone View, so the layout must leave it hidden.
        g = self.guild(True)
        g[1]['parent_id'] = self.CRYPTO
        steps = L.plan(g, L.full_layout(g, 'g'), 'g')
        self.assertFalse(any(s[0] == 'lock' for s in steps))
        self.assertIn(('stay_private', 'pc', 'proven-creators'), steps)
        self.assertIn('keep', L.describe(('stay_private', 'pc', 'proven-creators')))
        calls = []
        L.apply(lambda m, p, b=None: calls.append((m, p, b)) or {'id': 'n%d' % len(calls)}, 'g', g, steps, 'bot', 'g',
                L.full_layout(g, 'g'), {'proven-creators'})
        self.assertFalse([c for c in calls if c[1] == '/channels/pc' and 'permission_overwrites' in (c[2] or {})])

    def test_hidden_by_section_never_locked_public(self):
        g = self.guild(False)                  # no lock of its own; its section hides it
        g[2]['permission_overwrites'] = [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)}]
        g[1]['parent_id'] = self.CRYPTO
        self.assertFalse(any(s[0] == 'lock' for s in L.plan(g, L.full_layout(g, 'g'), 'g')))

    def test_made_public_read_only(self):
        g = self.guild(True)
        g[1]['parent_id'] = self.CRYPTO        # already moved
        g[1]['permission_overwrites'] = []     # members can see it (its section doesn't hide it)
        steps = L.plan(g, L.full_layout(g, 'g'), 'g')
        self.assertEqual([s for s in steps if s[1] == 'pc'], [('rename', 'pc', '🏅┃proven-creators', 'proven-creators'),
                                                          ('lock', 'pc', 'proven-creators')])
        calls = []
        L.apply(lambda m, p, b=None: calls.append((m, p, b)) or {'id': 'n%d' % len(calls)}, 'g', g, steps, 'bot', 'g',
                L.full_layout(g, 'g'), {'proven-creators'})
        ow = [c for c in calls if c[1] == '/channels/pc' and 'permission_overwrites' in c[2]][0][2]['permission_overwrites']
        self.assertEqual(ow, [{'id': 'g', 'type': 0, 'allow': str(L.READ_ONLY_ALLOW), 'deny': str(L.SEND)}])
        g[1]['permission_overwrites'] = ow
        g[1]['name'] = 'proven-creators'
        self.assertEqual([s for s in L.plan(g, L.full_layout(g, 'g'), 'g') if s[1] == 'pc'], [])   # second run: nothing

    def test_never_created(self):
        steps = L.plan([], None, None)
        self.assertIn(('missing', 'NAME:proven-creators', 'proven-creators'), steps)
        self.assertFalse(any(s[0] == 'create_channel' and 'proven' in s[2] for s in steps))


class Only(unittest.TestCase):
    def test_only_touches_named_channel(self):
        steps = [('move', 'pc', '🏅┃proven-creators', ProvenCreators.CRYPTO), ('move', 'ff', '🏈┃fantasy-football', 'lab'),
                 ('create_category', 'X'), ('delete', 'd', 'system-status', 'why')]
        self.assertEqual(L.only_steps(steps, {'proven-creators'}), [steps[0]])
        g = ProvenCreators().guild(True)
        calls = []
        L.apply(lambda m, p, b=None: calls.append((m, p, b)) or {'id': 'n'}, 'g', g, [steps[0]], 'bot', 'g',
                L.full_layout(g, 'g'), {'proven-creators'})
        self.assertEqual([c for c in calls if c[0] == 'PATCH'][0][2],
                         [{'id': 'pc', 'position': 2, 'parent_id': ProvenCreators.CRYPTO, 'lock_permissions': False}])


class DuplicateSections(unittest.TestCase):
    def test_empty_copy_deleted_only_once_emptied(self):
        home = '1576719640564998144'
        g = [{'id': home, 'name': 'PERSONAL', 'type': 4}, {'id': 'dup', 'name': 'PERSONAL', 'type': 4},
             {'id': 'a', 'name': 'x', 'type': 0, 'parent_id': 'dup'}]
        lay = [(home, 'PERSONAL', [('a', 'x')])]
        self.assertEqual(L.empty_duplicates(g, lay, []), [])                       # still holds a channel
        self.assertEqual(L.empty_duplicates(g, lay, [('move', 'a', 'x', home)]), [('delete_category', 'dup', 'PERSONAL')])
        self.assertEqual(L.empty_duplicates(g[1:], lay, [('move', 'a', 'x', home)]), [])   # no original to keep: never deleted


class Lab(unittest.TestCase):
    def priv(self, cid, name, parent='p1'):
        return {'id': cid, 'name': name, 'type': 0, 'parent_id': parent,
                'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)}]}

    def test_lab_name(self):
        self.assertEqual(L.lab_name('🪤-resting-orders'), 'resting-orders')
        self.assertEqual(L.lab_name('🩺┃system-status'), 'system-status')
        self.assertEqual(L.lab_name('meme-radar'), 'meme-radar')

    def test_private_channels_go_to_lab_public_extras_stay(self):
        cs = chans() + [self.priv('x1', '🪤-elon-watch'), self.priv('x2', 'system-status'),
                        {'id': 'x3', 'name': 'random-public', 'type': 0, 'parent_id': 'p1', 'permission_overwrites': []}]
        lay = L.full_layout(cs, 'g')
        secs = {name: chs for _, name, chs in lay}
        self.assertEqual(secs[L.LAB], [('x1', 'elon-watch')])
        self.assertEqual(secs['ADMIN'], [('x2', 'system-status')])
        steps = L.plan(cs, lay)
        self.assertIn(('create_category', L.LAB), steps)
        self.assertIn(('rename', 'x1', '🪤-elon-watch', 'elon-watch'), steps)
        self.assertFalse(any(s[1] == 'x3' for s in steps if len(s) > 1))

    def test_smart_trades_stays_private(self):
        # Whisk3y job #3 (2026-12-18): the layout tool must never make the private #smart-trades visible to members.
        onchain = '1581329047047114832'
        cs = chans() + [self.priv('st', 'smart-trades', onchain)]
        lay = L.full_layout(cs, 'g')
        steps = L.plan(cs, lay, 'g')
        self.assertFalse(any(s[0] in ('lock', 'create_channel') and s[1] == 'st' for s in steps))
        calls = []
        L.apply(lambda m, p, b=None: calls.append((m, p, b)) or {'id': 'n'}, 'g', cs, steps, 'bot', 'g', lay, None)
        for m, path, body in calls:
            items = body if isinstance(body, list) else [body or {}]
            for item in items:
                if path == '/channels/st' or item.get('id') == 'st':
                    for o in item.get('permission_overwrites') or []:
                        if o.get('id') == 'g':
                            self.assertFalse(int(o.get('allow') or 0) & L.VIEW)
                            self.assertTrue(int(o.get('deny') or 0) & L.VIEW)

    def test_blueprint_private_channels_stay_put(self):
        kalshi_intel = '1581329289901637685'
        cs = chans() + [{'id': kalshi_intel, 'name': 'KALSHI INTELLIGENCE', 'type': 4, 'position': 9,
                         'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(L.VIEW)}]},
                        dict(self.priv('k1', 'kalshi-alerts'), parent_id=kalshi_intel),
                        self.priv('x1', 'elon-watch')]
        lay = L.full_layout(cs, 'g')
        placed = [cid for _, _, chs in lay for cid, _ in chs]
        self.assertNotIn('k1', placed)          # the owner's Blueprint place wins
        self.assertIn('x1', placed)             # other private channels still go to TEST LAB
        self.assertFalse(any(len(s) > 1 and s[1] == 'k1' for s in L.plan(cs, lay)))

    def test_sections_by_name(self):
        cs = chans() + [self.priv('a', 'my-teams'), self.priv('b', 'bump'), self.priv('c', 'error-log'),
                        self.priv('d', 'bot-dry-run'), self.priv('e', 'meme-radar')]
        lay = L.full_layout(cs, 'g')
        self.assertEqual([n for _, n, _ in lay[-3:]], ['PERSONAL', L.LAB, 'ADMIN'])
        secs = {name: [c for c, _ in chs] for _, name, chs in lay}
        self.assertEqual(secs['PERSONAL'], ['a'])
        self.assertEqual(sorted(secs[L.LAB]), ['d', 'e'])
        self.assertEqual(sorted(secs['ADMIN']), ['b', 'c'])

    def test_rug_board_locked_read_only(self):
        cs = chans() + [{'id': '1578611799551377459', 'name': '🕵️-rug-wallets-board', 'type': 0, 'parent_id': 'c',
                         'permission_overwrites': []}]
        steps = L.plan(cs, None, 'g')
        self.assertIn(('lock', '1578611799551377459', 'rug-wallets'), steps)
        self.assertIn(('rename', '1578611799551377459', '🕵️-rug-wallets-board', 'rug-wallets'), steps)
        cs[-1]['permission_overwrites'] = [{'id': 'g', 'allow': str(L.READ_ONLY_ALLOW), 'deny': str(L.SEND)}]
        self.assertFalse(any(s[0] == 'lock' and s[1] == '1578611799551377459' for s in L.plan(cs, None, 'g')))

    def test_extra_system_status(self):
        now = 1800000000000
        def sf(days_ago):
            return str(int(now - days_ago * 86400000 - 1420070400000) << 22)
        cs = [{'id': 'live', 'name': 'system-status', 'type': 0, 'last_message_id': sf(0.01)},
              {'id': 'old', 'name': 'system-status', 'type': 0, 'last_message_id': sf(20)}]
        hooks = {'live': [{'id': 'h'}], 'old': []}
        api = lambda m, p, b=None: hooks[p.split('/')[2]]
        out, note = L.extra_singles(api, cs, now)
        self.assertEqual([o[0] for o in out], ['old'])
        hooks['old'] = [{'id': 'h2'}]                     # both have webhooks: unclear, delete nothing
        self.assertEqual(L.extra_singles(api, cs, now)[0], [])
        hooks['old'] = []
        cs[1]['last_message_id'] = sf(1)                  # recent post: keep it
        out, note = L.extra_singles(api, cs, now)
        self.assertEqual(out, [])
        self.assertIn('kept', note)

    def test_no_private_channels_no_lab(self):
        self.assertNotIn(L.LAB, [c[1] for c in L.full_layout(chans(), 'g')])

    def test_apply_makes_lab_private_and_graduates_hook(self):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if method == 'GET' and path.endswith('/channels'): return chans() + [self.priv('x1', '🪤-elon-watch')]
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
        grad = [c for c in calls if c[0] == 'POST' and (c[2] or {}).get('name') == 'graduates'][0][2]
        self.assertEqual(grad['permission_overwrites'][0]['deny'], str(L.SEND))
        dm = [c for c in calls if c[0] == 'POST' and c[1].startswith('/channels/') and c[1].endswith('/messages')]
        self.assertEqual(len(dm), 1)
        self.assertIn('DISCORD_GRADUATES_WEBHOOK', dm[0][2]['content'])


if __name__ == '__main__':
    unittest.main()


class TidyDec9(unittest.TestCase):
    def test_kalshi_gone_and_assistant_personal(self):   # KALSHI section deleted 2026-12-20 (owner)
        self.assertFalse([name for _, name, _ in L.LAYOUT if 'KALSHI' in name])
        self.assertEqual(L.section_for('🤖┃my-assistant'), 'PERSONAL')


class BlueprintV2(unittest.TestCase):
    """Dec 13: the owner's Blueprint V2 names and sections are what the layout keeps (nothing gets moved back)."""
    def test_names_and_sections(self):
        secs = {name: [n for _, n in chs] for _, name, chs in L.LAYOUT}
        self.assertIn('general', secs['COMMUNITY'])
        self.assertIn('support', secs['COMMUNITY'])
        self.assertIn('updates', secs['COMMUNITY'])
        self.assertIn('wins-and-losses', secs['COMMUNITY'])
        self.assertIn('graduates', secs['CRYPTO'])   # Dec 17: owner moved it back; no MEMECOIN SCANNERS
        self.assertNotIn('MEMECOIN SCANNERS', secs)
        self.assertIn('rug-wallets', secs['ON-CHAIN INTELLIGENCE'])
        self.assertEqual(L.section_for('🛠️・scanner-health'), 'ADMIN')
        self.assertIn('meme-scanner', L.KEEP_PRIVATE)
        self.assertNotIn('fantasy-football', L.KEEP_PRIVATE); self.assertIn('NAME:fantasy-football', L.READ_ONLY)

    def test_unknown_sections_keep_their_order(self):
        g = ProvenCreators().guild(True) + [{'id': 'bp', 'name': '💎 PREMIUM INTELLIGENCE', 'type': 4}]
        calls = []
        L.apply(lambda m, p, b=None: calls.append((m, p, b)) or {'id': 'n'}, 'g', g, [], 'bot', 'g',
                L.full_layout(g, 'g'), None)
        patches = [c for c in calls if c[0] == 'PATCH' and c[1].endswith('/channels')]
        self.assertTrue(patches)
        self.assertFalse(any('parent_id' not in x for x in patches[0][2]))   # no section was re-ordered
