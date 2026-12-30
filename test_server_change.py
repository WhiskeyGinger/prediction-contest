import unittest
import server_change as S

CHANS = [{'id': '1', 'name': '🌡️-weather-v2-the-old-weather-rules-kept-so-v3-has-something-to-beat', 'type': 0},
         {'id': '2', 'name': '🌡️-weather-v3', 'type': 0},
         {'id': '3', 'name': '📈┃kalshi-picks', 'type': 0},
         {'id': '4', 'name': '🎯-smart-bar', 'type': 0},
         {'id': '5', 'name': 'system-status', 'type': 0}, {'id': '6', 'name': 'system-status', 'type': 0},
         {'id': '9', 'name': 'KALSHI', 'type': 4}]


class Api:
    def __init__(self):
        self.calls = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me/guilds': return [{'id': 'g'}]
        if path == '/guilds/g/channels': return CHANS
        return {}


def run(**env):
    api = Api()
    code = S.main({'DISCORD_BOT_TOKEN': 't', **env}, api)
    return code, [c for c in api.calls if c[0] != 'GET']


class ServerChange(unittest.TestCase):
    def test_deletes_by_short_name(self):
        code, writes = run(MODE='apply', ACTION='delete', CHANNELS='weather-v2, weather-v3')
        self.assertEqual(code, 0)
        self.assertEqual(writes, [('DELETE', '/channels/1', None), ('DELETE', '/channels/2', None)])

    def test_plan_changes_nothing(self):
        self.assertEqual(run(ACTION='delete', CHANNELS='weather-v3'), (0, []))

    def test_core_channel_never_deleted(self):
        self.assertEqual(run(MODE='apply', ACTION='delete', CHANNELS='weather-v3, system-status'), (1, []))

    def test_unknown_or_ambiguous_name_stops_everything(self):
        self.assertEqual(run(MODE='apply', ACTION='delete', CHANNELS='weather-v3, nope'), (1, []))
        self.assertEqual(run(MODE='apply', ACTION='delete', CHANNELS='system-status'), (1, []))
        self.assertEqual(run(MODE='apply', ACTION='delete', CHANNELS='weather'), (1, []))   # no partial-word match

    def test_rename_and_topic(self):
        self.assertEqual(run(MODE='apply', ACTION='rename', CHANNELS='smart-bar', NEW_NAME='🎯-smart-bar-old')[1],
                         [('PATCH', '/channels/4', {'name': '🎯-smart-bar-old'})])
        self.assertEqual(run(MODE='apply', ACTION='topic', CHANNELS='smart-bar', TEXT='hi')[1],
                         [('PATCH', '/channels/4', {'topic': 'hi'})])
        self.assertEqual(run(MODE='apply', ACTION='rename', CHANNELS='smart-bar')[0], 1)


class JoinOption(unittest.TestCase):
    BOARD = {'enabled': True, 'mode': 0, 'default_channel_ids': ['1'],
             'prompts': [{'id': '10', 'type': 0, 'title': 'What are you here for?', 'single_select': False, 'required': True,
                          'in_onboarding': True, 'options': [{'id': '11', 'title': 'Kalshi Picks', 'description': 'd',
                                                              'emoji': {'id': None, 'name': '📈', 'animated': False},
                                                              'role_ids': ['100'], 'channel_ids': ['200']}]}]}
    ROLES = [{'id': '100', 'name': '🔔 Kalshi Picks'}, {'id': '101', 'name': '🔔 Meme Alerts'}]

    def test_adds_choice_and_keeps_the_rest(self):
        body, msg = S.join_option(self.BOARD, self.ROLES, {'id': '300', 'name': '🎓┃graduates'},
                                              '🐸 Meme coin alerts', 'Meme Alerts', 'New graduates', now=lambda: 1.8e9)
        opts = body['prompts'][0]['options']
        self.assertEqual(len(opts), 2)
        self.assertEqual(opts[0]['emoji_name'], '📈'); self.assertEqual(opts[0]['id'], '11')      # existing choice resent as-is
        self.assertEqual((opts[1]['title'], opts[1]['emoji_name'], opts[1]['role_ids'], opts[1]['channel_ids']),
                         ('Meme coin alerts', '🐸', ['101'], ['300']))
        self.assertEqual(body['default_channel_ids'], ['1']); self.assertIn('Meme Alerts', msg)

    def test_skips_when_already_there_or_role_missing(self):
        self.assertIsNone(S.join_option(self.BOARD, self.ROLES, {'id': '2', 'name': 'x'}, 'Kalshi', '🔔 Kalshi Picks')[0])
        self.assertIn('no role', S.join_option(self.BOARD, self.ROLES, {'id': '2', 'name': 'x'}, 'X', 'Nope')[1])

if __name__ == '__main__':
    unittest.main()


class Pin(unittest.TestCase):
    def fake(self, pins=()):
        calls = []
        chans = [{'id': 'K', 'type': 0, 'name': '🎯┃kalshi-picks'}, {'id': 'S', 'type': 0, 'name': '⏱️┃speed-check'}]
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'G'}]
            if path == '/guilds/G/channels': return chans
            if path == '/users/@me': return {'id': 'bot'}
            if path.endswith('/pins') and method == 'GET': return list(pins)
            if method == 'POST': return {'id': 'm1'}
            return {}
        return api, calls

    def env(self, mode):
        return {'DISCORD_BOT_TOKEN': 't', 'MODE': mode, 'ACTION': 'pin', 'CHANNELS': 'speed-check',
                'NEW_NAME': '⏱️ What this channel shows', 'TEXT': 'line one\\nline two'}

    def test_plan_changes_nothing(self):
        api, calls = self.fake()
        self.assertEqual(S.main(self.env('plan'), api), 0)
        self.assertFalse([c for c in calls if c[0] in ('POST', 'PUT', 'PATCH')])

    def test_apply_posts_and_pins(self):
        api, calls = self.fake()
        self.assertEqual(S.main(self.env('apply'), api), 0)
        post = next(c for c in calls if c[0] == 'POST')
        self.assertEqual(post[1], '/channels/S/messages')
        self.assertEqual(post[2]['embeds'][0]['description'], 'line one\nline two')
        self.assertIn(('PUT', '/channels/S/pins/m1', None), calls)

    def test_rerun_edits_in_place(self):
        api, calls = self.fake(pins=[{'id': 'old', 'author': {'id': 'bot'}, 'embeds': [{'title': '⏱️ What this channel shows'}]}])
        self.assertEqual(S.main(self.env('apply'), api), 0)
        self.assertTrue(any(c[0] == 'PATCH' and c[1] == '/channels/S/messages/old' for c in calls))
        self.assertFalse(any(c[0] == 'POST' for c in calls))


class AccessAndDescription(unittest.TestCase):
    """Dec 13: members' access (read-only / chat) and the server description, done by the bot."""
    def chans(self):
        lock = [{'id': 'G', 'type': 0, 'allow': str(1 << 16), 'deny': str((1 << 10) | (1 << 11))}]
        return [{'id': 'cat', 'type': 4, 'name': '━━ 📈 KALSHI ━━', 'permission_overwrites': lock},
                {'id': 'kp', 'type': 0, 'name': '📈┃kalshi-picks', 'parent_id': 'cat',
                 'permission_overwrites': lock + [{'id': 'bot', 'type': 1, 'allow': '1024', 'deny': '0'}]},
                {'id': 'sp', 'type': 0, 'name': '🎫┃support', 'permission_overwrites': []}]

    def test_read_only_section_and_channel(self):
        steps = S.access_plan(self.chans(), 'G', ['kalshi', 'kalshi-picks'], 'read-only')
        self.assertEqual([c['id'] for c, _ in steps], ['cat', 'kp'])
        ow = steps[1][1]
        self.assertEqual(ow[0], {'id': 'G', 'type': 0, 'allow': str((1 << 10) | (1 << 16) | (1 << 6)), 'deny': str(1 << 11)})
        self.assertIn({'id': 'bot', 'type': 1, 'allow': '1024', 'deny': '0'}, ow)   # other overwrites kept

    def test_chat_lets_members_type_and_use_tickets(self):
        (c, ow), = S.access_plan(self.chans(), 'G', ['support'], 'chat')
        allow = int(ow[0]['allow'])
        for bit in (10, 11, 16, 38):
            self.assertTrue(allow & (1 << bit))
        self.assertEqual(S.access_plan([dict(c, permission_overwrites=ow)], 'G', ['support'], 'chat'), [])  # rerun: nothing

    def test_bad_input_stops(self):
        with self.assertRaises(ValueError):
            S.access_plan(self.chans(), 'G', ['support'], 'public')
        with self.assertRaises(ValueError):
            S.access_plan(self.chans(), 'G', ['nope'], 'chat')

    def test_apply_and_description(self):
        calls = []
        def api(m, p, b=None):
            calls.append((m, p, b))
            return {'description': 'old'} if m == 'GET' else {}
        self.assertEqual(S.access(api, 'G', self.chans(), ['support'], 'chat', 'plan'), 0)
        self.assertFalse([c for c in calls if c[0] == 'PATCH'])
        S.access(api, 'G', self.chans(), ['support'], 'chat', 'apply')
        self.assertEqual(calls[-1][1], '/channels/sp')
        self.assertEqual(S.description(api, 'G', 'x' * 121, 'apply'), 1)
        S.description(api, 'G', 'New text', 'apply')
        self.assertEqual(calls[-1], ('PATCH', '/guilds/G', {'description': 'New text'}))


class PlainNames(unittest.TestCase):
    """Owner, 2026-12-18: no emojis in channel or category names."""
    CHANS = [
        {'id': 'c1', 'name': '━━ 📌 START HERE ━━', 'type': 4, 'position': 0},
        {'id': 'c2', 'name': '💎 PREMIUM INTELLIGENCE', 'type': 4, 'position': 1},
        {'id': 't1', 'name': '👋┃welcome', 'type': 0, 'parent_id': 'c1', 'position': 0},
        {'id': 't2', 'name': '🏆┃pick’em-contest', 'type': 0, 'parent_id': 'c1', 'position': 1},
        {'id': 't3', 'name': 'ultimate-meme', 'type': 0, 'parent_id': 'c2', 'position': 0},
        {'id': 't4', 'name': '🛠️・scanner-health', 'type': 0, 'parent_id': 'c2', 'position': 1},
        {'id': 't5', 'name': '🧪', 'type': 0, 'parent_id': 'c2', 'position': 2},
        {'id': 't6', 'name': '🎓┃ultimate-meme', 'type': 0, 'parent_id': 'c2', 'position': 3},   # would clash with t3
        {'id': 'v1', 'name': '🔊 Game Night', 'type': 2, 'parent_id': 'c1', 'position': 0},
    ]

    def test_plan(self):
        steps, skipped = S.plain_names_plan(self.CHANS)
        self.assertEqual([(cid, new) for cid, _, new, _ in steps],
                         [('c1', 'START HERE'), ('c2', 'PREMIUM INTELLIGENCE'), ('t1', 'welcome'), ('v1', 'Game Night'),
                          ('t2', 'pick’em-contest'), ('t4', 'scanner-health')])
        self.assertEqual([n for n, _ in skipped], ['🧪', '🎓┃ultimate-meme'])

    def test_apply_renames_by_id_and_keeps_going_after_an_error(self):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/channels/t2': raise RuntimeError('Discord 403 on PATCH /channels/t2')
            return {}
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(S.plain_names(api, self.CHANS, 'apply', sleep=lambda s: None), 1)
        self.assertEqual(len(calls), 6)
        self.assertIn(('PATCH', '/channels/c1', {'name': 'START HERE'}), calls)
        self.assertTrue(all(set(b) == {'name'} for _, _, b in calls))   # only names change

    def test_plan_mode_changes_nothing(self):
        calls = []
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            S.plain_names(lambda *a: calls.append(a), self.CHANS, 'plan')
        self.assertEqual(calls, [])


class BotAccess(unittest.TestCase):
    CHANS = [{'id': 'cat', 'name': 'LIVE INTELLIGENCE', 'type': 4, 'permission_overwrites': []},
             {'id': 'n', 'name': 'breaking-news', 'type': 0, 'parent_id': 'cat',
              'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(1 << 11)},
                                        {'id': 'bot', 'type': 1, 'allow': '0', 'deny': str(1 << 29)}]},
             {'id': 'x', 'name': 'x-feed', 'type': 0, 'parent_id': 'cat', 'permission_overwrites': []},
             {'id': 'o', 'name': 'general', 'type': 0, 'parent_id': 'other', 'permission_overwrites': []}]

    def test_section_covers_its_channels_and_keeps_members_rule(self):
        have = S.BOT_WANT & ~(1 << 51)          # no Pin Messages server-wide: not granted
        steps = S.bot_access_plan(self.CHANS, ['live intelligence'], 'bot', have)
        self.assertEqual([c['id'] for c, _ in steps], ['cat', 'n', 'x'])
        ow = {c['id']: o for c, o in steps}
        news = {o['id']: o for o in ow['n']}
        self.assertEqual(news['g']['deny'], str(1 << 11))                  # members stay read-only
        self.assertEqual(int(news['bot']['allow']), have)
        self.assertEqual(int(news['bot']['deny']), 0)                      # old deny on Manage Webhooks lifted
        self.assertFalse(int(news['bot']['allow']) & (1 << 51))

    def test_nothing_when_already_allowed(self):
        chans = [{'id': 'x', 'name': 'x-feed', 'type': 0, 'permission_overwrites':
                  [{'id': 'bot', 'type': 1, 'allow': str(S.BOT_WANT), 'deny': '0'}]}]
        self.assertEqual(S.bot_access_plan(chans, ['x-feed'], 'bot', S.BOT_WANT), [])


    def test_new_channel_found_by_its_id(self):
        # create() hands over the new channel's ID (Dec 21: #live-calls was made, then bot access stopped on it)
        steps = S.bot_access_plan(self.CHANS, ['x'], 'bot', S.BOT_WANT)
        self.assertEqual([c['id'] for c, _ in steps], ['x'])


class PublicDefaults(unittest.TestCase):
    def test_private_default_channels_are_dropped(self):
        hide = [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(1 << 10)}]
        chans = [{'id': 'cat', 'name': 'ADMIN', 'type': 4, 'permission_overwrites': hide},
                 {'id': 'a', 'name': 'welcome', 'type': 0, 'permission_overwrites': []},
                 {'id': 'b', 'name': 'mod-log', 'type': 0, 'parent_id': 'cat', 'permission_overwrites': []},
                 {'id': 'c', 'name': 'rules', 'type': 0, 'parent_id': 'cat',
                  'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': str(1 << 10), 'deny': '0'}]},
                 {'id': 'd', 'name': 'staff', 'type': 0, 'permission_overwrites': hide}]
        self.assertEqual(S.public_defaults(chans, 'g', ['a', 'b', 'c', 'd', 'gone']), (['a', 'c'], ['mod-log', 'staff', 'gone']))


class DropJoinOption(unittest.TestCase):
    def test_removes_only_options_giving_the_role(self):
        board = {'prompts': [{'id': 'p', 'title': 'What are you here for?', 'options': [
            {'id': 'o1', 'title': 'Meme alerts', 'role_ids': ['r1'], 'channel_ids': ['c'], 'emoji': {'name': '🐸'}},
            {'id': 'o2', 'title': 'Major volume spikes', 'role_ids': ['r2'], 'channel_ids': ['v'], 'emoji': {'name': '🔥'}}]}]}
        roles = [{'id': 'r1', 'name': 'Meme Alerts'}, {'id': 'r2', 'name': 'Major Spikes'}]
        body, msg = S.drop_join_option(board, roles, 'Major Spikes')
        self.assertEqual([o['id'] for o in body['prompts'][0]['options']], ['o1'])
        self.assertIn('Major volume spikes', msg)
        self.assertIsNone(S.drop_join_option({'prompts': body['prompts']}, roles, 'Major Spikes')[0])


class MoveAction(unittest.TestCase):
    def test_move_needs_a_section_name_and_reports_privacy(self):
        with self.assertRaises(ValueError):
            S.plan([{'id': 'a', 'name': 'smart-trades', 'type': 0}], 'move', ['smart-trades'])
        steps = S.plan([{'id': 'a', 'name': 'smart-trades', 'type': 0}], 'move', ['smart-trades'], 'ON-CHAIN INTELLIGENCE')
        self.assertEqual(steps[0][0], 'move')
        chans = [{'id': 'lab', 'name': 'TEST LAB', 'type': 4, 'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': str(1 << 10)}]},
                 {'id': 'a', 'name': 'smart-trades', 'type': 0, 'parent_id': 'lab', 'permission_overwrites': []}]
        self.assertTrue(S.hidden_from_everyone(chans[1], chans, 'g'))
class HouseBots(unittest.TestCase):
    def test_worker_bots_from_house_webhooks_only(self):
        def api(m, p, b=None):
            return [{'name': 'Odds & Ends · Breaking News', 'user': {'id': 'w1', 'bot': True, 'username': 'Whisk3y'}},
                    {'name': 'WHISK3Y Pump Calls', 'user': {'id': 'w1', 'bot': True, 'username': 'Whisk3y'}},
                    {'name': 'Carl-bot logs', 'user': {'id': 'c1', 'bot': True, 'username': 'Carl-bot'}},
                    {'name': 'Odds & Ends · X', 'user': {'id': 'u1', 'bot': False, 'username': 'owner'}}]
        self.assertEqual(S.house_bots(api, 'g', {'id': 'me', 'username': 'Odds & Ends'}), {'me': 'Odds & Ends', 'w1': 'Whisk3y'})


class CreateChannel(unittest.TestCase):
    PREM = [{'id': '70', 'name': 'PREMIUM INTELLIGENCE', 'type': 4,
             'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '1024', 'deny': '2048'}]},
            {'id': '71', 'name': 'pump-calls', 'type': 0, 'parent_id': '70'}]

    def test_plan_copies_section_permissions(self):
        body, line = S.create_plan(self.PREM, ['Premium Chat'], 'premium intelligence', 'Talk here')
        self.assertEqual(body['name'], 'premium-chat')
        self.assertEqual(body['parent_id'], '70')
        self.assertEqual(body['permission_overwrites'], self.PREM[0]['permission_overwrites'])
        self.assertEqual(body['topic'], 'Talk here')
        self.assertIn('same permissions', line)

    def test_refuses_existing_name_or_missing_section(self):
        with self.assertRaises(ValueError):
            S.create_plan(self.PREM, ['pump-calls'], 'PREMIUM INTELLIGENCE')
        with self.assertRaises(ValueError):
            S.create_plan(self.PREM, ['premium-chat'], 'NOPE')
        with self.assertRaises(ValueError):
            S.create_plan(self.PREM, ['a', 'b'], 'PREMIUM INTELLIGENCE')

    def test_plan_mode_changes_nothing(self):
        global CHANS
        old, CHANS = CHANS, self.PREM
        try:
            code, writes = run(ACTION='create', CHANNELS='premium-chat', NEW_NAME='PREMIUM INTELLIGENCE')
        finally:
            CHANS = old
        self.assertEqual(code, 0)
        self.assertEqual(writes, [])


class AppOnly(unittest.TestCase):
    APP = '1338396395136221184'
    V = 1 << 10

    def chans(self, **home):
        hide = [{'id': 'G', 'type': 0, 'allow': '0', 'deny': str(self.V)}]
        return [{'id': '1', 'name': 'START', 'type': 4}, {'id': '2', 'name': 'general', 'type': 0, 'permission_overwrites': []},
                {'id': '3', 'name': 'premium', 'type': 0, 'permission_overwrites': hide},
                dict({'id': '9', 'name': 'x-provider-phanes', 'type': 0, 'permission_overwrites': hide}, **home)]

    def test_one_channel_and_nothing_else(self):
        p = S.app_only_plan(self.chans(), 'G', ['x-provider-phanes'], self.APP)
        self.assertEqual([(c['id'], a, d) for c, a, d, _ in p], [('9', S.APP_WANT, 0), ('1', 0, self.V), ('2', 0, self.V)])
        self.assertFalse(S.APP_WANT & ((1 << 3) | (1 << 4) | (1 << 5) | (1 << 13) | (1 << 28)))

    def test_refuses_an_open_channel_or_a_bad_id(self):
        for ch, app in ((self.chans(permission_overwrites=[]), self.APP), (self.chans(), 'Phanes')):
            with self.assertRaises(ValueError):
                S.app_only_plan(ch, 'G', ['x-provider-phanes'], app)

    def go(self, roles, member=True, mode='apply'):
        calls = []

        def api(m, p, body=None):
            if m == 'PUT':
                return calls.append((p, body))
            if '/members/' in p:
                if not member:
                    raise RuntimeError('404')
                return {'user': {'bot': True, 'username': 'Phanes'}, 'roles': ['R']}
            return [{'id': 'R', 'permissions': str(roles)}]
        return S.app_only(api, 'G', self.chans(), ['x-provider-phanes'], self.APP, mode), calls

    def test_locks_first_its_channel_last(self):
        code, calls = self.go(0)
        self.assertEqual(code, 0)
        self.assertEqual([p.split('/')[2] for p, _ in calls], ['1', '2', '9'])

    def test_stops_on_admin_or_when_missing_and_plan_writes_nothing(self):
        self.assertEqual(self.go(8), (1, []))
        self.assertEqual(self.go(0, member=False), (1, []))
        self.assertEqual(self.go(0, mode='plan'), (0, []))


class AppShape(unittest.TestCase):
    def test_tells_the_build_but_no_text(self):
        i = '2000000000000000001'
        m = {'author': {'bot': True, 'id': 'H', 'username': 'SecretName'}, 'webhook_id': 'H', 'application_id': 'APP', 'content': 'SecretText',
             'embeds': [{'url': 'https://x.com/SecretName/status/' + i, 'title': 'SecretText'}],
             'components': [{'components': [{'url': 'https://x.com/SecretName/status/' + i}, {'url': 'https://secret.test/a'}]}]}
        s = S.message_shape(m, 'APP')
        self.assertEqual((s['webhook'], s['app owns it'], s['author is the app'], s['different posts']), (True, True, False, 1))
        self.assertNotIn('Secret', str(s))
        self.assertNotIn(i, str(s))


class HideFromJoinMenu(unittest.TestCase):
    def test_removes_channel_from_defaults_and_options(self):
        board = {'enabled': True, 'mode': 0, 'default_channel_ids': ['1', '2', '3'],
                 'prompts': [{'id': 'p', 'type': 0, 'title': 'What?', 'single_select': False, 'required': False, 'in_onboarding': True,
                              'options': [{'id': 'a', 'title': 'Kalshi', 'role_ids': [], 'channel_ids': ['2']},
                                          {'id': 'b', 'title': 'Memes', 'role_ids': ['r'], 'channel_ids': ['2', '5']}]}]}
        body, msg = S.onboarding_without(board, ['2'])
        self.assertEqual(body['default_channel_ids'], ['1', '3'])
        self.assertEqual([o['id'] for o in body['prompts'][0]['options']], ['b'])
        self.assertEqual(body['prompts'][0]['options'][0]['channel_ids'], ['5'])
        self.assertEqual(S.onboarding_without(board, ['9'])[0], None)


class DeleteSection(unittest.TestCase):
    CH = [{'id': '9', 'name': 'KALSHI', 'type': 4}, {'id': '1', 'name': 'kalshi-picks', 'type': 0, 'parent_id': '9'},
          {'id': '2', 'name': 'whale-buys', 'type': 0, 'parent_id': '9'}, {'id': '3', 'name': 'general', 'type': 0}]

    def test_section_deleted_after_its_channels(self):
        steps = S.plan(self.CH, 'delete', ['KALSHI', 'kalshi-picks', 'whale-buys'])
        self.assertEqual(len(steps), 3)

    def test_section_with_other_channels_left_is_refused(self):
        with self.assertRaises(ValueError):
            S.plan(self.CH, 'delete', ['KALSHI', 'kalshi-picks'])


class CleanOld(unittest.TestCase):
    def fake(self, msgs):
        calls = []
        chans = [{'id': 'W', 'type': 0, 'name': 'welcome'}, {'id': 'R', 'type': 0, 'name': 'rules'}, {'id': 'C', 'type': 0, 'name': 'general'}]
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'G'}]
            if path == '/guilds/G/channels': return chans
            if path == '/guilds/G': return {'owner_id': 'own'}
            if path == '/users/@me': return {'id': 'bot'}
            if path.startswith('/channels/W/messages'): return msgs.get('W', [])
            if path.startswith('/channels/R/messages'): return msgs.get('R', [])
            return {}
        return api, calls

    def env(self, mode, chans='welcome, rules'):
        return {'DISCORD_BOT_TOKEN': 't', 'MODE': mode, 'ACTION': 'clean-old', 'CHANNELS': chans}

    W = [{'id': 'new', 'author': {'id': 'bot'}, 'timestamp': '2026-12-21T23:08:00Z', 'embeds': [{'title': 'Welcome to WHISK3Y Intelligence'}]},
         {'id': 'img', 'author': {'id': 'bot'}, 'timestamp': '2026-12-14T03:30:40Z', 'content': '', 'embeds': [], 'attachments': [{}]},
         {'id': 'old', 'author': {'id': 'bot'}, 'timestamp': '2026-12-14T03:30:00Z', 'embeds': [{'title': '👋 Welcome to Odds & Ends!'}]},
         {'id': 'far', 'author': {'id': 'bot'}, 'timestamp': '2026-12-10T00:00:00Z', 'content': '', 'embeds': []},
         {'id': 'person', 'author': {'id': 'x'}, 'timestamp': '2026-12-14T03:30:10Z', 'content': '', 'embeds': []}]

    def test_welcome_deletes_old_card_and_its_empty_post_only(self):
        api, calls = self.fake({'W': self.W})
        self.assertEqual(S.main(self.env('apply', 'welcome'), api), 0)
        self.assertEqual(sorted(c[1] for c in calls if c[0] == 'DELETE'), ['/channels/W/messages/img', '/channels/W/messages/old'])

    def test_plan_deletes_nothing(self):
        api, calls = self.fake({'W': self.W})
        self.assertEqual(S.main(self.env('plan'), api), 0)
        self.assertFalse([c for c in calls if c[0] == 'DELETE'])

    def test_rules_kept_until_new_card_is_pinned(self):
        old = {'id': 'r0', 'author': {'id': 'own'}, 'timestamp': '2026-11-27T03:52:00Z', 'content': '# 📜 Server Rules\nBe nice'}
        api, calls = self.fake({'R': [old]})
        self.assertEqual(S.main(self.env('apply', 'rules'), api), 0)
        self.assertFalse([c for c in calls if c[0] == 'DELETE'])
        card = {'id': 'r1', 'author': {'id': 'bot'}, 'pinned': True, 'timestamp': '2026-12-22T15:00:00Z', 'embeds': [{'title': '📜 Server Rules'}]}
        api, calls = self.fake({'R': [card, old]})
        self.assertEqual(S.main(self.env('apply', 'rules'), api), 0)
        self.assertEqual([c[1] for c in calls if c[0] == 'DELETE'], ['/channels/R/messages/r0'])

    def test_other_channels_refused(self):
        api, calls = self.fake({})
        self.assertEqual(S.main(dict(self.env('apply'), CHANNELS='welcome, general'), api), 1)
        self.assertFalse([c for c in calls if c[0] == 'DELETE'])


class DeleteSpam(unittest.TestCase):
    MSGS = [{'id': 'ad', 'author': {'id': 'x'}, 'timestamp': '2026-11-28T07:13:00Z', 'content': 'Hey,\n@everyone\nWelcome to Infinite Options'},
            {'id': 'hi', 'author': {'id': 'y'}, 'timestamp': '2026-12-23T02:36:00Z', 'content': 'Hey everyone'},
            {'id': 'own', 'author': {'id': 'own'}, 'timestamp': '2026-12-01T00:00:00Z', 'content': '@everyone big news'},
            {'id': 'bot', 'author': {'id': 'b2', 'bot': True}, 'timestamp': '2026-12-01T00:00:00Z', 'content': '@here poll'},
            {'id': 'hook', 'author': {'id': 'h'}, 'webhook_id': 'w', 'timestamp': '2026-12-01T00:00:00Z', 'content': '@everyone'}]

    def fake(self):
        calls = []
        chans = [{'id': 'P', 'type': 0, 'name': 'pick-talk'}, {'id': 'O', 'type': 0, 'name': 'off-topic'}]
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'G'}]
            if path == '/guilds/G/channels': return chans
            if path == '/guilds/G': return {'owner_id': 'own'}
            if path == '/users/@me': return {'id': 'bot'}
            if path.startswith('/channels/'): return self.MSGS
            return {}
        return api, calls

    def test_only_member_everyone_pings(self):
        self.assertEqual([m['id'] for m in S.spam_posts(self.MSGS, 'bot', 'own')], ['ad'])

    def test_plan_deletes_nothing_and_apply_deletes_ads(self):
        api, calls = self.fake()
        env = {'DISCORD_BOT_TOKEN': 't', 'MODE': 'plan', 'ACTION': 'delete-spam', 'CHANNELS': 'pick-talk, off-topic, nope'}
        self.assertEqual(S.main(env, api), 0)
        self.assertFalse([c for c in calls if c[0] == 'DELETE'])
        api, calls = self.fake()
        self.assertEqual(S.main(dict(env, MODE='apply'), api), 0)
        self.assertEqual(sorted(c[1] for c in calls if c[0] == 'DELETE'), ['/channels/O/messages/ad', '/channels/P/messages/ad'])
