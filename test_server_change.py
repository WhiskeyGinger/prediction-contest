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


if __name__ == '__main__':
    unittest.main()
