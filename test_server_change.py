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
        self.assertEqual(run(MODE='apply', ACTION='delete', CHANNELS='weather-v3, kalshi-picks'), (1, []))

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
