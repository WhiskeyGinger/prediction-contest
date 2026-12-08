import unittest
import ping


class FakeApi:
    def __init__(self): self.calls, self.uploads = [], []
    def __call__(self, method, path, body=None): self.calls.append((method, path, body)); return {'id': '9'}
    def upload(self, path, body, files): self.uploads.append((path, body)); return {}
    def with_file(self, *a): return 'file'


class PingTest(unittest.TestCase):
    def test_new_posts_in_private_channel_ping_owner_once(self):
        api = FakeApi(); w = ping.wrap(api, ['100'], '7', env={})
        w('POST', '/channels/100/messages', {'content': 'hi', 'allowed_mentions': {'parse': []}})
        w('POST', '/channels/100/messages', {'content': '<@7> already', 'allowed_mentions': {'users': ['7']}})
        w('POST', '/channels/100/messages', {'embeds': [{}], 'allowed_mentions': {'parse': []}})
        self.assertEqual(api.calls[0][2], {'content': '<@7> hi', 'allowed_mentions': {'parse': [], 'users': ['7']}})
        self.assertEqual(api.calls[1][2]['content'], '<@7> already')
        self.assertEqual(api.calls[1][2]['allowed_mentions']['users'], ['7'])
        self.assertEqual(api.calls[2][2]['content'], '<@7>')

    def test_edits_other_channels_and_reads_untouched(self):
        api = FakeApi(); w = ping.wrap(api, ['100'], '7', env={})
        body = {'content': 'x', 'allowed_mentions': {'parse': []}}
        w('PATCH', '/channels/100/messages/5', body)
        w('POST', '/channels/200/messages', body)
        w('GET', '/channels/100/messages?limit=5')
        w('POST', '/channels/100/typing')
        self.assertEqual([c[2] for c in api.calls], [body, body, None, None])
        self.assertEqual(w.with_file(), 'file')

    def test_upload_and_off_switch(self):
        api = FakeApi(); w = ping.wrap(api, ['100'], '7', env={})
        w.upload('/channels/100/messages', {'content': 'card'}, [])
        self.assertEqual(api.uploads[0][1]['content'], '<@7> card')
        self.assertIs(ping.wrap(api, ['100'], '7', env={'OWNER_PINGS': 'off'}), api)
        self.assertIs(ping.wrap(api, ['100'], '', env={}), api)

    def test_long_text_stays_under_discord_limit(self):
        api = FakeApi(); w = ping.wrap(api, ['100'], '7', env={})
        w('POST', '/channels/100/messages', {'content': 'a' * 2000})
        self.assertEqual(len(api.calls[0][2]['content']), 2000)


if __name__ == '__main__':
    unittest.main()
