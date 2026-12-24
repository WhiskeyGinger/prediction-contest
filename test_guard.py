import unittest

import guard as GD
from test_community import Api, kit, sid, NOW, MAIN, OWNER

NOW_MS = NOW * 1000
DAY = GD.DAY


def member(uid, avatar='a', username='joe'):
    return {'user': {'id': uid, 'avatar': avatar, 'username': username}}


def audit(eid, user, action, target='t'):
    return {'id': str(eid), 'user_id': user, 'action_type': action, 'target_id': target}


class Pure(unittest.TestCase):
    def test_alt_score(self):
        self.assertEqual(GD.alt_score({'avatar': 'x', 'username': 'joe'}, 0, 400, False)[0], 0)
        score, why = GD.alt_score({'avatar': None, 'username': 'crypto48213'}, 0, 0, True)
        self.assertGreaterEqual(score, 3)
        self.assertIn('no avatar', why)

    def test_nuke_limits(self):
        acts = [{'u': 'x', 't': NOW_MS, 'a': 12}, {'u': 'x', 't': NOW_MS, 'a': 32}]
        self.assertEqual(GD.nuke_trips(acts, NOW_MS), {})
        acts.append({'u': 'x', 't': NOW_MS, 'a': 12})
        self.assertIn('x', GD.nuke_trips(acts, NOW_MS))
        old = [{'u': 'y', 't': NOW_MS - 20 * GD.MIN, 'a': 22}] * 5
        self.assertEqual(GD.nuke_trips(old, NOW_MS), {})            # outside the 10-minute window

    def test_raid_needs_volume_and_young_accounts(self):
        old = [{'id': str(i), 't': NOW_MS, 'days': 900} for i in range(10)]
        self.assertFalse(GD.raid(old, NOW_MS)[0])
        young = [{'id': str(i), 't': NOW_MS, 'days': 1} for i in range(8)]
        self.assertTrue(GD.raid(young, NOW_MS)[0])
        self.assertFalse(GD.raid(young[:7], NOW_MS)[0])


class AntiNuke(unittest.TestCase):
    def test_rogue_admin_loses_roles_and_webhooks(self):
        main = Api(MAIN, {('GET', '/guilds/g/members/rogue'): {'user': {'id': 'rogue'}}})
        whisk = Api('whisk')
        k = kit(main, whisk)
        k.guard.on_audit([audit(1, 'rogue', 12), audit(2, 'rogue', 32), audit(3, 'rogue', 50, 'hook9'),
                          audit(4, 'rogue', 12)], {'rogue': 'Rogue'})
        self.assertIn(('PATCH', '/guilds/g/members/rogue', {'roles': []}), main.calls)
        self.assertIn(('DELETE', '/webhooks/hook9', None), main.calls)
        self.assertIn('Possible nuke by Rogue', whisk.calls[-1][2]['content'])
        n = len(main.calls)
        k.guard.on_audit([audit(5, 'rogue', 12)], {})              # already handled: no repeat within the hour
        self.assertFalse(any(c[0] == 'PATCH' for c in main.calls[n:]))

    def test_owner_and_our_bots_are_trusted(self):
        main = Api(MAIN)
        k = kit(main)
        k.guard.on_audit([audit(i, OWNER, 12) for i in range(5)] + [audit(9 + i, MAIN, 22) for i in range(5)], {})
        self.assertFalse(any(c[0] in ('PATCH', 'DELETE') for c in main.calls))

    def test_rogue_bot_is_kicked(self):
        main = Api(MAIN, {('GET', '/guilds/g/members/b'): {'user': {'id': 'b', 'bot': True}}})
        k = kit(main)
        k.guard.on_audit([audit(i, 'b', 22) for i in range(4)], {})
        self.assertIn(('DELETE', '/guilds/g/members/b', None), main.calls)

    def test_guard_off_only_reports(self):
        main = Api(MAIN)
        k = kit(main)
        k.guard.on = False
        k.guard.on_audit([audit(i, 'x', 12) for i in range(3)], {})
        self.assertFalse(any(c[0] in ('PATCH', 'DELETE') for c in main.calls))
        self.assertTrue(any('GUARD=off' in (c[2] or {}).get('content', '') for c in main.calls if c[0] == 'POST'))

    def test_foreign_bot_add_reported(self):
        main = Api(MAIN)
        k = kit(main)
        k.guard.on_audit([audit(1, 'someone', 28)], {'someone': 'Sam'})
        self.assertTrue(any('A bot was added by Sam' in (c[2] or {}).get('content', '') for c in main.calls))


class Joins(unittest.TestCase):
    def roles(self):
        return {('GET', '/guilds/g/roles'): [{'id': 'nr', 'name': GD.NEWCOMER[0]}]}

    def test_new_account_gated_and_flagged_old_one_not(self):
        main = Api(MAIN, self.roles())
        k = kit(main)
        days = {'new': 1, 'old': 900}
        lines = k.guard.on_joins([member('new', None, 'trader77777'), member('old')], NOW_MS, days.get)
        self.assertIn(('PUT', '/guilds/g/members/new/roles/nr', None), main.calls)
        self.assertNotIn(('PUT', '/guilds/g/members/old/roles/nr', None), main.calls)
        self.assertEqual(len(lines), 1); self.assertIn('alt or throwaway', lines[0])
        self.assertEqual(set(k.state['guard']['drip']), {'new', 'old'})

    def test_raid_pauses_invites_and_gates_everyone(self):
        main = Api(MAIN, self.roles())
        k = kit(main)
        joins = [member(str(i)) for i in range(5)] + [member('o%d' % i) for i in range(3)]
        days = lambda uid: 900 if uid.startswith('o') else 0
        k.guard.on_joins(joins, NOW_MS, days)
        lock = [c for c in main.calls if c[1] == '/guilds/g/incident-actions']
        self.assertEqual(len(lock), 1); self.assertIn('invites_disabled_until', lock[0][2])
        self.assertIn(('PUT', '/guilds/g/members/o1/roles/nr', None), main.calls)   # old account in the burst gated too
        k.guard.on_joins([member('late')], NOW_MS + 60_000, days)
        self.assertEqual(len([c for c in main.calls if c[1] == '/guilds/g/incident-actions']), 1)  # no second lockdown

    def test_gate_expires(self):
        main = Api(MAIN, self.roles())
        k = kit(main)
        k.guard.on_joins([member('new')], NOW_MS, lambda u: 0)
        k.state['guard']['gated'] = True
        k.clock = lambda: NOW + 25 * 3600
        k.guard.tick()
        self.assertIn(('DELETE', '/guilds/g/members/new/roles/nr', None), main.calls)
        self.assertEqual(k.state['guard']['newcomers'], {})

    def test_gate_overwrites_community_but_not_ask(self):
        main = Api(MAIN, self.roles())
        k = kit(main)
        chans = [{'id': 'sec', 'type': 4, 'name': '━━ 💬 COMMUNITY ━━'},
                 {'id': 'gen', 'type': 0, 'name': '💬┃general', 'parent_id': 'sec'},
                 {'id': 'ask', 'type': 0, 'name': '❓┃ask-barkeep', 'parent_id': 'sec'},
                 {'id': 'oth', 'type': 0, 'name': 'free-games', 'parent_id': 'x'}]
        self.assertEqual(k.guard.ensure_gate(chans), 1)
        self.assertIn(('PUT', '/channels/gen/permissions/nr', {'type': 0, 'allow': '0', 'deny': str(GD.GATE_DENY)}), main.calls)
        chans[1]['permission_overwrites'] = [{'id': 'nr', 'deny': str(GD.GATE_DENY)}]
        self.assertEqual(k.guard.ensure_gate(chans), 0)


class Drip(unittest.TestCase):
    def test_three_dms_on_schedule_and_opt_out(self):
        main, whisk = Api(MAIN), Api('whisk', {('POST', '/users/@me/channels'): {'id': 'dm'}})
        k = kit(main, whisk)
        k.state['guard'] = GD.blank()
        k.state['guard']['gated'] = True
        k.state['guard']['drip'] = {'m1': {'j': NOW_MS, 'n': 0}, 'm2': {'j': NOW_MS, 'n': 0}}
        k.guard.tick()
        self.assertEqual(sum(1 for c in whisk.calls if c[1] == '/channels/dm/messages'), 0)   # too early
        k.clock = lambda: NOW + 2 * 3600
        k.guard.tick()
        self.assertEqual(sum(1 for c in whisk.calls if c[1] == '/channels/dm/messages'), 2)
        self.assertIn('Reply "no dms"', whisk.calls[-1][2]['content'])
        self.assertIn('no more tip DMs', k.guard.command('m2', 'no dms'))
        k.clock = lambda: NOW + 8 * 86400
        k.guard.tick(); k.guard.tick()
        sent = [c for c in whisk.calls if c[1] == '/channels/dm/messages']
        self.assertEqual(len(sent), 3)                  # m1: 1-hour tip, then only the 7-day one (3-day skipped); m2 opted out
        self.assertIn('One week in', sent[-1][2]['content'])
        self.assertNotIn('m1', k.state['guard']['drip'])
        self.assertIsNone(k.guard.command('m1', 'follow NVDA'))

    def test_left_member_dropped(self):
        whisk = Api('whisk')
        k = kit(Api(MAIN), whisk)
        k.state['members'] = {'someone': 'x'}
        k.state['guard'] = dict(GD.blank(), gated=True, drip={'gone': {'j': 0, 'n': 0}})
        k.guard.tick()
        self.assertEqual(k.state['guard']['drip'], {})
        self.assertFalse(whisk.calls)


if __name__ == '__main__':
    unittest.main()
