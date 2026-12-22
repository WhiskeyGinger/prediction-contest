import copy
import unittest

import whisk3y_layout as W

G, PREM, INTEL, WIDGET, NEW, OWNER = W.GUILD, '900', '901', '902', '903', '1'
MAIN, SCAN = list(W.BOTS)
CHAT_OW = [{'id': G, 'type': 0, 'allow': str(W.CHAT), 'deny': '0'}]
HIDE = [{'id': G, 'type': 0, 'allow': '0', 'deny': str(W.VIEW)}]


def roles():
    return [{'id': G, 'name': '@everyone', 'permissions': '1', 'managed': False},
            {'id': PREM, 'name': W.ROLE, 'permissions': '0', 'managed': False},
            {'id': INTEL, 'name': 'Whisk3y Intelligence', 'permissions': str(W.VIEW | W.HISTORY), 'managed': True, 'tags': {'bot_id': SCAN}},
            {'id': WIDGET, 'name': 'Whisk3y widget', 'permissions': '0', 'managed': True},
            {'id': NEW, 'name': '🌱 Newcomer', 'permissions': '0', 'managed': False}]


OLD_NAMES = {'general-chat': 'general', 'bot-logs': 'error-log'}


def server():
    """The live server before the change: every channel sits in one old section, hidden or public as it was."""
    out = [{'id': s[0], 'type': 4, 'name': 'OLD %d' % i, 'position': 50 - i, 'permission_overwrites': []} for i, s in enumerate(W.LAYOUT)]
    n = 0
    for sid, _, _, items in W.LAYOUT:
        for cid, name, tier in items:
            if not cid:
                continue
            n += 1
            stays = name in ('wallet-confluence', 'crypto-results')
            out.append({'id': cid, 'type': 0, 'name': OLD_NAMES.get(name, name), 'position': 100 - n, 'topic': W.PLACEHOLDER + ' x' if name in W.FINISH_TOPICS else '',
                        'parent_id': sid if stays else W.LAYOUT[0][0],
                        'permission_overwrites': copy.deepcopy(CHAT_OW if tier == W.KEEP and name != 'daily-recap' else HIDE)})
    out.append({'id': '77', 'type': 4, 'name': '—ADMIN—', 'position': 0, 'permission_overwrites': copy.deepcopy(HIDE)})
    out.append({'id': '78', 'type': 0, 'name': 'my-assistant', 'parent_id': '77', 'position': 0, 'permission_overwrites': copy.deepcopy(HIDE)})
    return out


class Fake:
    def __init__(self, chans=None):
        self.chans, self.roles, self.writes, self.msgs, self.humans = chans or server(), roles(), [], {}, set()

    def __call__(self, method, path, body=None):
        if method == 'GET':
            if path.endswith('/channels'): return copy.deepcopy(self.chans)
            if path.endswith('/roles'): return copy.deepcopy(self.roles)
            if path.endswith('/onboarding'): return {'prompts': []}
            if path.endswith('/pins'): return [m for m in self.msgs.get(path.split('/')[2], []) if m.get('pinned')]
            if '/messages?' in path: return [m for m in self.msgs.get(path.split('/')[2], []) if m.get('type') == 6]
            if '/members/' in path: return {'user': {'bot': path.split('/')[-1] not in self.humans}}
            if path == '/users/@me': return {'id': MAIN}
            return {'owner_id': OWNER}
        self.writes.append((method, path, copy.deepcopy(body)))
        p = path.split('/')
        if method == 'POST' and p[-1] == 'channels':
            c = dict(copy.deepcopy(body), id=str(5000 + len(self.chans)), position=0)
            self.chans.append(c)
            return c
        if method == 'PATCH' and p[-1] == 'channels':
            for x in body:
                next(c for c in self.chans if c['id'] == x['id'])['position'] = x['position']
        elif method == 'PATCH' and len(p) == 3:
            next(c for c in self.chans if c['id'] == p[2]).update({k: v for k, v in body.items() if k != 'lock_permissions'})
        elif method == 'PATCH':
            next(m for m in self.msgs[p[2]] if m['id'] == p[4]).update(body)
        elif method == 'POST':
            box = self.msgs.setdefault(p[2], [])
            box.append(dict(body, id='m%d' % len(box), author={'id': MAIN}, type=0))
            return box[-1]
        elif method == 'PUT':
            next(m for m in self.msgs[p[2]] if m['id'] == p[4])['pinned'] = True
            self.msgs[p[2]].append({'id': 'n', 'type': 6, 'author': {'id': MAIN}})
        elif method == 'DELETE' and p[3] == 'pins':
            next(m for m in self.msgs[p[2]] if m['id'] == p[4])['pinned'] = False
        elif method == 'DELETE':
            self.msgs[p[2]] = [m for m in self.msgs[p[2]] if m['id'] != p[4]]
        return {}

    def by(self, name):
        return next(c for c in self.chans if c['name'] == name)

    def go(self, step='layout', mode='apply'):
        self.writes = []
        return W.run(self, G, copy.deepcopy(self.chans), step, mode)


class Layout(unittest.TestCase):
    def test_plan_changes_nothing(self):
        a = Fake()
        self.assertEqual((a.go(mode='plan'), a.writes), (0, []))

    def test_apply_gives_the_approved_layout_and_verifies(self):
        a = Fake()
        ids = {c['id'] for c in a.chans}
        self.assertEqual(a.go(), 0)
        self.assertTrue(ids <= {c['id'] for c in a.chans})                       # nothing deleted, every ID kept
        self.assertFalse([w for w in a.writes if w[0] == 'DELETE' or '/roles' in w[1] or '/members/' in w[1]])
        for sid, name, _, items in W.LAYOUT:
            self.assertEqual(next(c for c in a.chans if c['id'] == sid)['name'], name)
            got = [c['name'] for c in sorted((c for c in a.chans if c.get('parent_id') == sid), key=lambda c: c['position'])]
            self.assertEqual(got, [n for _, n, _ in items])

    def test_approved_channels_all_present(self):
        extras = {'rules', 'learn', 'weekly-recap', 'daily-recap', 'ask-whisk3y', 'updates', 'trade-discussion', 'pick-talk',
                  'wins-and-losses', 'off-topic', 'league', 'smart-trades', 'pump-alpha', 'whisk3y-meme-scanner'}
        names = [n for _, _, _, items in W.LAYOUT for _, n, _ in items]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(len(set(names) - extras), W.APPROVED)

    def test_rerun_is_a_no_op(self):
        a = Fake()
        a.go()
        self.assertEqual((a.go(), a.writes), (0, []))

    def test_section_checked_scanners_keep_their_section(self):
        a = Fake()
        a.go()
        for name in ('wallet-confluence', 'crypto-results'):
            cid = a.by(name)['id']
            self.assertFalse([w for w in a.writes if w[1] == '/channels/' + cid and 'parent_id' in w[2]])

    def test_a_move_always_carries_its_permissions(self):
        a = Fake()
        a.go()
        for _, path, body in a.writes:
            if isinstance(body, dict) and 'parent_id' in body and path.startswith('/channels/'):
                self.assertIn('permission_overwrites', body)
                self.assertIs(body['lock_permissions'], False)

    def test_pump_calls_bot_rights_unchanged(self):
        a = Fake()
        c = a.by('whisk3y-calls')
        c['permission_overwrites'].append({'id': INTEL, 'type': 0, 'allow': str(W.VIEW | W.HISTORY), 'deny': '0'})
        a.go()
        ow = {o['id']: o for o in a.by('whisk3y-calls')['permission_overwrites']}
        self.assertNotIn(SCAN, ow)
        self.assertEqual(int(ow[INTEL]['allow']), W.VIEW | W.HISTORY)
        self.assertTrue(int(ow[PREM]['deny']) & W.SEND)

    def test_one_channel_only(self):
        a = Fake()
        c = a.by('whisk3y-calls')
        c.update(name='pump-calls', parent_id='77')
        before = copy.deepcopy([x for x in a.chans if x is not c])
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'layout', 'plan', only={'whisk3y-calls'}), 0)
        self.assertEqual(a.writes, [])
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'layout', 'apply', only={'whisk3y-calls'}), 0)
        self.assertEqual([p for _, p, _ in a.writes], ['/channels/1580587849584222308'])
        self.assertEqual((c['name'], c['parent_id']), ('whisk3y-calls', '1581329042290901142'))
        ow = {o['id']: o for o in c['permission_overwrites']}
        self.assertTrue(int(ow[G]['deny']) & W.VIEW)
        self.assertTrue(int(ow[PREM]['allow']) & W.VIEW and int(ow[PREM]['deny']) & W.SEND)
        self.assertEqual([x for x in a.chans if x is not c], before)
        old = W.guide_body('pump-calls', W.PUMP, {})
        a.msgs[c['id']] = [dict(old, id='m0', author={'id': MAIN}, type=0, pinned=True)]
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'guides', 'apply', only={'whisk3y-calls'}), 0)
        self.assertEqual([m['embeds'][0]['title'] for m in a.msgs[c['id']]], ['Whisk3y Calls: live test'])
        a.msgs[c['id']][0]['embeds'][0]['title'] = 'Whisk3y Calls: in testing'          # the pin from before the launch
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'guides', 'apply', only={'whisk3y-calls'}), 0)
        self.assertEqual([m['embeds'][0]['title'] for m in a.msgs[c['id']]], ['Whisk3y Calls: live test'])
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'layout', 'apply', only={'nope'}), 1)
        self.assertEqual(W.run(a, G, copy.deepcopy(a.chans), 'finish', 'apply', only={'whisk3y-calls'}), 1)

    def test_smart_trades_does_not_become_a_scanner_input(self):
        a = Fake()
        c = a.by('smart-trades')
        c['permission_overwrites'].append({'id': SCAN, 'type': 1, 'allow': str(W.BOT_POST), 'deny': '0'})
        self.assertEqual(a.go(), 0)
        self.assertNotIn(SCAN, [o['id'] for o in a.by('smart-trades')['permission_overwrites']])
        self.assertEqual((a.go(), a.writes), (0, []))

    def test_keep_channels_are_not_repermissioned(self):
        a = Fake()
        before = {c['name']: copy.deepcopy(c['permission_overwrites']) for c in a.chans}
        a.go()
        for n in ('learn', 'daily-recap', 'off-topic'):
            self.assertEqual(a.by(n)['permission_overwrites'], before[n])

    def test_stops_when_another_role_or_person_could_see_premium(self):
        for kind, who in ((0, NEW), (1, '42')):
            a = Fake()
            a.humans = {'42'}
            a.by('volume-spikes')['permission_overwrites'].append({'id': who, 'type': kind, 'allow': str(W.VIEW), 'deny': '0'})
            self.assertEqual((a.go(), a.writes), (1, []))

    def test_stops_on_a_missing_channel_duplicate_or_powerful_role(self):
        a = Fake([c for c in server() if c['name'] != 'volume-spikes'])
        self.assertEqual((a.go(), a.writes), (1, []))
        a = Fake(server() + [{'id': '9', 'type': 0, 'name': 'bot-logs', 'position': 0, 'permission_overwrites': []}])
        self.assertEqual((a.go(), a.writes), (1, []))
        a = Fake()
        a.roles[1]['permissions'] = '8'
        self.assertEqual((a.go(), a.writes), (1, []))


class Verify(unittest.TestCase):
    def test_catches_leaks(self):
        leaks = {'volume-spikes': W.VIEW, 'rug-wallets': W.VIEW, 'my-assistant': W.VIEW}
        for name, bit in leaks.items():
            a = Fake()
            a.go()
            c = a.by(name)
            c['permission_overwrites'] = W.overwrite(c['permission_overwrites'], G, 0, bit, 0)
            self.assertEqual((a.go('verify'), a.writes), (1, []), name)

    def test_effective_follows_discords_order(self):
        ow = [{'id': G, 'type': 0, 'allow': '0', 'deny': str(W.VIEW)}, {'id': PREM, 'type': 0, 'allow': str(W.VIEW), 'deny': '0'},
              {'id': 'u', 'type': 1, 'allow': '0', 'deny': str(W.VIEW)}]
        self.assertFalse(W.effective(W.VIEW, ow, G))
        self.assertTrue(W.effective(0, ow, G, [PREM]) & W.VIEW)
        self.assertFalse(W.effective(0, ow, G, [PREM], 'u'))
        self.assertTrue(W.effective(W.ADMIN, ow, G) & W.VIEW)


class Guides(unittest.TestCase):
    def test_every_member_channel_has_a_guide(self):
        for _, _, _, items in W.LAYOUT:
            for _, name, tier in items:
                if tier not in (W.KEEP, W.PRIVATE, W.UNREAD) and name != 'rules':
                    self.assertTrue(W.GUIDES[name][1] and W.GUIDES[name][2], name)

    def test_text_is_safe_for_scanners_and_links_resolve(self):
        import re
        names = {n for _, _, _, items in W.LAYOUT for _, n, _ in items}
        for name, (topic, title, text) in W.GUIDES.items():
            self.assertNotRegex(text or '', r'\$[A-Za-z]|\b[1-9A-HJ-NP-Za-km-z]{32,44}\b', name)
            self.assertNotIn('kalshi', (str(topic) + str(text)).lower())
            self.assertLessEqual(len(text or ''), 4000)
            for ref in re.findall(r'\{#([^}]*)\}', text or ''):
                self.assertIn(ref, names)

    def test_pins_once_edits_in_place_and_holds_two_topics(self):
        a = Fake()
        a.go()
        self.assertEqual(a.go('guides'), 0)
        self.assertTrue(a.by('near-graduation')['topic'].startswith(W.PLACEHOLDER))
        self.assertFalse(any(m['type'] == 6 for box in a.msgs.values() for m in box))
        self.assertEqual((a.go('guides'), a.writes), (0, []))
        box = a.msgs[a.by('support')['id']]
        box[0]['embeds'][0]['description'] = 'old'
        a.go('guides')
        self.assertEqual((len(box), [w[0] for w in a.writes]), (1, ['PATCH']))

    def test_old_welcome_is_unpinned_not_deleted(self):
        a = Fake()
        a.go()
        box = a.msgs.setdefault(a.by('welcome')['id'], [])
        box.append({'id': 'old', 'type': 0, 'pinned': True, 'author': {'id': MAIN}, 'embeds': [{'title': '👋 Welcome to Odds & Ends!'}]})
        box.append({'id': 'other', 'type': 0, 'pinned': True, 'author': {'id': 'x'}, 'embeds': [{'title': '👋 Welcome to Odds & Ends!'}]})
        a.go('guides')
        self.assertEqual([m.get('pinned') for m in box[:2]], [False, True])
        self.assertEqual((a.go('guides'), a.writes), (0, []))

    def test_finish_renames_and_updates_topics(self):
        a = Fake()
        a.go(); a.go('guides')
        board = a.msgs[a.by('trending-tokens')['id']]
        self.assertIn('starting soon', board[0]['embeds'][0]['description'])
        self.assertEqual(a.go('finish'), 0)
        self.assertNotIn('starting soon', board[0]['embeds'][0]['description'])
        self.assertEqual(len(board), 1)
        self.assertFalse(a.by('near-graduation')['topic'].startswith(W.PLACEHOLDER))
        self.assertEqual(a.by('proven-caller-alerts')['id'], '1584585651356045322')
        self.assertEqual(len(a.msgs['1584585651356045322']), 1)
        for step in ('layout', 'guides', 'finish'):
            self.assertEqual((a.go(step), a.writes), (0, []), step)


class OldLayout(unittest.TestCase):
    def test_old_tools_cannot_undo_the_new_layout(self):
        import layout
        a = Fake()
        a.go()
        a.writes = []
        api = lambda m, p, b=None: [{'id': G}] if p == '/users/@me/guilds' else a(m, p, b)
        self.assertEqual((layout.main({'DISCORD_BOT_TOKEN': 'x', 'MODE': 'apply'}, api), a.writes), (0, []))



class Launch(unittest.TestCase):
    """The owner's onboarding spec (2026-12-22): 7 starting channels, one optional multi-choice alerts question."""
    NAMES = list(W.DEFAULT_CHANNELS) + [n for *_, chs in W.ALERTS for n in chs]

    def chans(self):
        out = [{'id': 'c%d' % i, 'type': 0, 'name': n, 'permission_overwrites': []} for i, n in enumerate(dict.fromkeys(self.NAMES))]
        for c in out:
            if c['name'] in ('volume-spikes', 'breakouts', 'proven-caller-alerts', 'ultimate-meme'):
                c['permission_overwrites'] = copy.deepcopy(HIDE)          # premium: the option still puts it in the sidebar
        return out

    def old_board(self):
        return {'enabled': True, 'mode': 0, 'default_channel_ids': ['sec1', 'sec2'], 'prompts': [
            {'id': 'p', 'type': 0, 'title': 'What are you here for?', 'single_select': False, 'required': True, 'in_onboarding': True,
             'options': [{'id': 'o1', 'title': 'Meme coin alerts', 'description': None, 'role_ids': ['meme'], 'channel_ids': ['c9'],
                          'emoji': {'id': None, 'name': '🐸', 'animated': False}}]}]}

    def test_builds_the_owner_menu(self):
        body, notes, make = W.join_menu(self.old_board(), self.chans(), G, roles() + [{'id': 'meme', 'name': '🔔 Meme Alerts'}])
        ids = {c['name']: c['id'] for c in self.chans()}
        self.assertEqual(body['default_channel_ids'], [ids[n] for n in W.DEFAULT_CHANNELS])
        p = body['prompts'][0]
        self.assertEqual((p['id'], p['title'], p['required'], p['single_select']), ('p', 'Which alerts are you interested in?', False, False))
        self.assertEqual([o['title'] for o in p['options']], ['Volume Spikes', 'Breakouts', 'Live Calls', 'Ultimate Meme Intelligence',
                                                              'New Launches & Graduations', 'Live X Feed', 'Breaking News & Narratives'])
        launches = p['options'][4]
        self.assertEqual(launches['role_ids'], ['meme'])                  # the existing graduate pings keep working
        self.assertEqual(launches['channel_ids'], [ids['new-launches'], ids['near-graduation'], ids['graduates']])
        self.assertNotIn(W.ROLE, [r for o in p['options'] for r in o['role_ids']])   # premium is never a join-menu choice
        self.assertEqual(make, ['🔔 Breakouts', '🔔 Live Calls', '🔔 News', '🔔 Ultimate Meme', '🔔 Volume Spikes', '🔔 X Feed'])
        self.assertTrue(any('starting channels' in n for n in notes))

    def test_rerun_changes_nothing(self):
        rs = roles() + [{'id': 'r' + a[3], 'name': a[3]} for a in W.ALERTS]
        body, _, _ = W.join_menu(self.old_board(), self.chans(), G, rs)
        live = dict(body, prompts=[dict(body['prompts'][0], options=[dict(o, emoji={'id': None, 'name': o['emoji_name']}) for o in body['prompts'][0]['options']])])
        self.assertEqual(W.join_menu(live, self.chans(), G, rs), (None, [], []))

    def test_hidden_starting_channel_stops_everything(self):
        c = self.chans()
        next(x for x in c if x['name'] == 'support')['permission_overwrites'] = copy.deepcopy(HIDE)
        with self.assertRaises(ValueError):
            W.join_menu(self.old_board(), c, G, roles())

    def test_apply_makes_roles_then_menu_and_removes_only_the_misposted_boards(self):
        chans = self.chans()
        dash = next(c for c in chans if c['name'] == 'dashboard')['id']
        msg = lambda i, t, who=MAIN, pin=False: {'id': i, 'author': {'id': who}, 'pinned': pin, 'embeds': [{'title': t}]}
        msgs = [msg('a', '📈 Kalshi picks · record since Dec 2'), msg('b', '📊 Odds & Ends · Live dashboard'), msg('c', '🖥️ WHISK3Y Live Dashboard', pin=True),
                msg('d', '📊 Odds & Ends · Live dashboard', who='5')]
        writes = []

        def api(method, path, body=None):
            if method != 'GET':
                writes.append((method, path, body))
                return {'id': 'new-' + body['name']} if path.endswith('/roles') else {}
            if path.endswith('/onboarding'): return self.old_board()
            if path.endswith('/roles'): return roles() + [{'id': 'meme', 'name': '🔔 Meme Alerts'}]
            if '/messages?' in path: return msgs
            if path == '/users/@me': return {'id': MAIN}
            return {'description': W.DESCRIPTION}
        self.assertEqual(W.run(api, W.GUILD, chans, 'launch', 'plan'), 0)
        self.assertEqual(writes, [])
        self.assertEqual(W.run(api, W.GUILD, chans, 'launch', 'apply'), 0)
        made = [b['name'] for m, p, b in writes if m == 'POST' and p.endswith('/roles')]
        self.assertEqual(len(made), 6)
        put = next(b for m, p, b in writes if m == 'PUT')
        self.assertEqual(put['prompts'][0]['options'][0]['role_ids'], ['new-🔔 Volume Spikes'])
        self.assertLess([w[0] for w in writes].index('POST'), [w[0] for w in writes].index('PUT'))
        self.assertEqual([p for m, p, b in writes if m == 'DELETE'], ['/channels/%s/messages/a' % dash, '/channels/%s/messages/b' % dash])
        self.assertTrue(len(W.DESCRIPTION) <= 120)


class Buttons(unittest.TestCase):
    def test_logo_file_is_in_the_repo(self):
        import os
        self.assertTrue(os.path.getsize(os.path.join(os.path.dirname(os.path.abspath(W.__file__)), 'assets', 'whisk3y-logo.png')) < 300_000)

    def test_welcome_and_dashboard_get_the_dashboard_button(self):
        for name in ('welcome', 'dashboard'):
            body = W.guide_body(name, W.FREE, {})
            self.assertEqual(body['components'][0]['components'][0]['url'], W.DASH)
            self.assertEqual(body['embeds'][0]['thumbnail']['url'], W.LOGO)
            self.assertTrue(W.same_embed(dict(body), body))
            self.assertFalse(W.same_embed({'embeds': body['embeds']}, body))   # an old card without the button gets updated
            self.assertFalse(W.same_embed(dict(body, embeds=[dict(body['embeds'][0], thumbnail=None)]), body))   # or without the logo
        self.assertNotIn('components', W.guide_body('rules' if W.GUIDES['rules'][1] else 'announcements', W.FREE, {}))


if __name__ == '__main__':
    unittest.main()
