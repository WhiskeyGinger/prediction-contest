import unittest, io, contextlib
import practice_channel as P

LIKE = {'id': 'r', 'name': '🪤-resting-orders', 'type': 0, 'parent_id': 'cat', 'position': 4,
        'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': '1024'}]}
ENV = {'DISCORD_BOT_TOKEN': 't', 'OWNER_ID': '42', 'MODE': 'apply'}


class FakeApi:
    def __init__(self, chans, hooks=()):
        self.chans, self.hooks, self.calls = chans, list(hooks), []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me/guilds': return [{'id': 'g'}]
        if path == '/guilds/g/channels' and method == 'GET': return self.chans
        if path == '/guilds/g/channels' and method == 'POST': return {'id': 'new', 'name': body['name']}
        if path.endswith('/webhooks') and method == 'GET': return self.hooks
        if path.endswith('/webhooks'): return {'id': 'w1', 'token': 'secrettoken'}
        if path == '/users/@me/channels': return {'id': 'dm', 'to': body['recipient_id']}
        if path == '/guilds/g': return {'owner_id': '777'}
        return {}


class PracticeChannel(unittest.TestCase):
    def test_plan_changes_nothing(self):
        api = FakeApi([LIKE])
        self.assertEqual(P.main({**ENV, 'MODE': 'plan'}, api), 0)
        self.assertEqual({m for m, _, _ in api.calls}, {'GET'})

    def test_apply_copies_privacy_and_dms_link_without_printing_it(self):
        import io, contextlib
        api = FakeApi([LIKE]); out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(P.main(ENV, api), 0)
        made = next(b for m, p, b in api.calls if m == 'POST' and p == '/guilds/g/channels')
        self.assertEqual((made['name'], made['parent_id'], made['permission_overwrites']),
                         ('⭐-favorite-orders', 'cat', LIKE['permission_overwrites']))
        dm = next(b for m, p, b in api.calls if p == '/channels/dm/messages')
        self.assertIn('https://discord.com/api/webhooks/w1/secrettoken', dm['content'])
        self.assertIn('DISCORD_TEST_FAVORITE_WEBHOOK', dm['content'])
        self.assertNotIn('secrettoken', out.getvalue())

    def test_rerun_reuses_channel_and_webhook(self):
        api = FakeApi([LIKE, {'id': 'f', 'name': '⭐-favorite-orders', 'type': 0}], hooks=[{'id': 'w0', 'token': 'x'}])
        self.assertEqual(P.main(ENV, api), 0)
        self.assertFalse(any(m == 'POST' and (p == '/guilds/g/channels' or p.endswith('/webhooks')) for m, p, _ in api.calls))

    def test_owner_falls_back_to_server_owner(self):
        api = FakeApi([LIKE])
        self.assertEqual(P.main({**ENV, 'OWNER_ID': ''}, api), 0)
        self.assertIn(('POST', '/users/@me/channels', {'recipient_id': '777'}), api.calls)

    def test_name_style_follows_the_server(self):
        self.assertEqual(P.channel_name({'name': '🪤┃resting-orders'}, 'favorite-orders', '⭐'), '⭐┃favorite-orders')
        self.assertEqual(P.channel_name({'name': 'test-resting-orders'}, 'favorite-orders', '⭐'), 'favorite-orders')
        api = FakeApi([{**LIKE, 'name': 'test-resting-orders'}])                     # old test- names still found
        self.assertEqual(P.main(ENV, api), 0)

    def test_cannot_see_private_channels_without_admin(self):
        api = FakeApi([])
        self.assertEqual(P.main(ENV, api), 1)
        self.assertFalse(any(m == 'POST' for m, _, _ in api.calls))



if __name__ == '__main__':
    unittest.main()


class MembersChannel(unittest.TestCase):
    def test_copies_a_public_channel_and_names_the_right_repo(self):
        pub = {'id': 'fg', 'name': '🎮┃free-games', 'type': 0, 'parent_id': 'members', 'position': 2,
               'permission_overwrites': [], 'topic': 'Free games'}
        api = FakeApi([LIKE, pub]); out = io.StringIO()
        env = {'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply', 'OWNER_ID': '9', 'CHANNEL': 'graduates', 'EMOJI': '🎓', 'LIKE': 'free-games',
               'SECRET': 'DISCORD_GRADUATES_WEBHOOK', 'REPO': 'meme-radar', 'TOPIC': 'Meme coins that just left Pump.fun'}
        with contextlib.redirect_stdout(out): self.assertEqual(P.main(env, api), 0)
        made = [b for m, p, b in api.calls if m == 'POST' and p.endswith('/channels') and b and b.get('type') == 0][0]
        self.assertEqual((made['name'], made['parent_id'], made['permission_overwrites'], made['topic']),
                         ('🎓┃graduates', 'members', [], 'Meme coins that just left Pump.fun'))
        dm = [b for m, p, b in api.calls if m == 'POST' and p.endswith('/messages')][0]['content']
        self.assertIn('**meme-radar**', dm); self.assertIn('DISCORD_GRADUATES_WEBHOOK', dm)
        self.assertNotIn('discord.com/api/webhooks', out.getvalue())

