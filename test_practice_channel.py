import unittest, io, contextlib
import practice_channel as P

LIKE = {'id': 'r', 'name': '🪤-resting-orders', 'type': 0, 'parent_id': 'cat', 'position': 4,
        'permission_overwrites': [{'id': 'g', 'type': 0, 'allow': '0', 'deny': '1024'}]}
ENV = {'DISCORD_BOT_TOKEN': 't', 'OWNER_ID': '42', 'MODE': 'apply'}   # no GitHub token: the old DM-the-link path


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
                         ('favorite-orders', 'cat', LIKE['permission_overwrites']))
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
        self.assertEqual(P.channel_name({'name': '🪤┃resting-orders'}, 'favorite-orders', '⭐'), 'favorite-orders')   # no emojis (2026-12-18)
        self.assertEqual(P.channel_name({'name': 'test-resting-orders'}, 'favorite-orders', '⭐'), 'favorite-orders')
        api = FakeApi([{**LIKE, 'name': 'test-resting-orders'}])                     # old test- names still found
        self.assertEqual(P.main(ENV, api), 0)

    def test_cannot_see_private_channels_without_admin(self):
        api = FakeApi([])
        self.assertEqual(P.main(ENV, api), 1)
        self.assertFalse(any(m == 'POST' for m, _, _ in api.calls))




class AutoSaveSecret(unittest.TestCase):
    def test_saved_to_github_and_dm_has_no_link(self):
        import io, contextlib
        saved = []
        api = FakeApi([LIKE]); out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = P.main({**ENV, 'STARTER_TOKEN': 'gh', 'REPO': 'Kalshi-Formula-6', 'SECRET': 'DISCORD_TEST_X_WEBHOOK'}, api,
                       save=lambda tok, repo, name, val: saved.append((tok, repo, name, val)))
        self.assertEqual(r, 0)
        self.assertEqual(saved, [('gh', 'Kalshi-Formula-6', 'DISCORD_TEST_X_WEBHOOK', 'https://discord.com/api/webhooks/w1/secrettoken')])
        dm = next(b for m, p, b in api.calls if p == '/channels/dm/messages')['content']
        self.assertIn('Nothing for you to do', dm); self.assertNotIn('secrettoken', dm); self.assertNotIn('secrettoken', out.getvalue())

    def test_secret_dm_only_dms_the_link_and_saves_nothing(self):
        import io, contextlib
        saved = []
        api = FakeApi([{'id': 'x', 'name': '🐦-x-feed', 'type': 0}]); out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = P.main({**ENV, 'STARTER_TOKEN': 'gh', 'SECRET': 'dm', 'CHANNEL': 'x-feed', 'LIKE': 'x-feed'}, api,
                       save=lambda *a: saved.append(a))
        self.assertEqual((r, saved), (0, []))
        self.assertFalse(any(m == 'POST' and p == '/guilds/g/channels' for m, p, _ in api.calls))   # existing channel reused
        dm = next(b for m, p, b in api.calls if p == '/channels/dm/messages')['content']
        self.assertIn('https://discord.com/api/webhooks/w1/secrettoken', dm); self.assertNotIn('GitHub', dm)
        self.assertNotIn('secrettoken', out.getvalue())

    def test_falls_back_to_dm_when_saving_fails(self):
        api = FakeApi([LIKE])
        self.assertEqual(P.main({**ENV, 'STARTER_TOKEN': 'gh'}, api, save=lambda *a: 'GitHub 403'), 0)
        dm = next(b for m, p, b in api.calls if p == '/channels/dm/messages')['content']
        self.assertIn('https://discord.com/api/webhooks/w1/secrettoken', dm)

    def test_save_secret_encrypts_with_the_repo_key(self):
        calls = []
        def call(tok, method, path, body=None):
            calls.append((method, path, body))
            return {'key': 'PUBKEY', 'key_id': 'k1'} if method == 'GET' else {}
        self.assertIsNone(P.save_secret('gh', 'meme-radar', 'S', 'v', call, lambda k, v: 'enc(%s,%s)' % (k, v)))
        self.assertEqual(calls[1], ('PUT', '/repos/WhiskeyGinger/meme-radar/actions/secrets/S', {'encrypted_value': 'enc(PUBKEY,v)', 'key_id': 'k1'}))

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
                         ('graduates', 'members', [], 'Meme coins that just left Pump.fun'))
        dm = [b for m, p, b in api.calls if m == 'POST' and p.endswith('/messages')][0]['content']
        self.assertIn('**meme-radar**', dm); self.assertIn('DISCORD_GRADUATES_WEBHOOK', dm)
        self.assertNotIn('discord.com/api/webhooks', out.getvalue())

