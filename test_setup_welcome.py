import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import setup as S
import welcome as W
from test_health import FakeHttp, NOW, iso

CHANS = [{'id': str(i), 'name': n, 'type': 0} for i, n in enumerate(
    ['👋┃welcome', '📊┃dashboard', '📈┃kalshi-picks', '🏆┃pick’em-contest', '🐋┃whale-buys'])]


class Setup(unittest.TestCase):
    def api(self, pins=(), emojis=()):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path, body))
            if path == '/users/@me/guilds': return [{'id': 'g'}]
            if path == '/users/@me': return {'id': 'bot'}
            if path.endswith('/channels'): return CHANS
            if path.endswith('/emojis') and method == 'GET': return [{'name': n, 'id': 'e' + n} for n in emojis]
            if path.endswith('/emojis'): return {'id': 'new-' + body['name']}
            if path.endswith('/pins'): return list(pins)
            if '/members/' in path: return {'roles': ['br']}
            if path.endswith('/roles'): return [{'id': 'g'}, {'id': 'br', 'managed': True}]
            if method == 'POST': return {'id': 'msg1'}
            return {}
        return api, calls

    def test_plan_changes_nothing(self):
        api, calls = self.api()
        self.assertEqual(S.main(env={'DISCORD_BOT_TOKEN': 't'}, api=api), 0)
        self.assertEqual({c[0] for c in calls}, {'GET'})

    def test_apply_uploads_missing_emoji_posts_and_pins(self):
        api, calls = self.api(emojis=['oe_win'])
        sent = []
        S.cardkit.render, old = (lambda *a, **k: None), S.cardkit.render
        try:
            S.main(env={'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply'}, api=api)
        finally:
            S.cardkit.render = old
        uploaded = [c[2]['name'] for c in calls if c[0] == 'POST' and c[1].endswith('/emojis')]
        self.assertEqual(len(uploaded), len(S.emoji_files()) - 1); self.assertNotIn('oe_win', uploaded)
        guide = [c for c in calls if c[0] == 'POST' and c[1] == '/channels/0/messages'][0][2]
        text = json.dumps(guide, ensure_ascii=False)
        self.assertIn('<#1>', text); self.assertIn('<:oe_win:eoe_win>', text)
        self.assertIn(('PUT', '/channels/0/pins/msg1', None), calls)
        self.assertTrue(any(c[0] == 'PUT' and c[1] == '/channels/0/permissions/br' for c in calls))

    def test_rerun_updates_pinned_guide(self):
        api, calls = self.api(pins=[{'id': 'old', 'author': {'id': 'bot'}, 'embeds': [{'title': S.GUIDE_TITLE}]}])
        S.cardkit.render, old = (lambda *a, **k: None), S.cardkit.render
        try:
            S.main(env={'DISCORD_BOT_TOKEN': 't', 'MODE': 'apply'}, api=api)
        finally:
            S.cardkit.render = old
        self.assertTrue(any(c[0] == 'PATCH' and c[1] == '/channels/0/messages/old' for c in calls))
        self.assertFalse(any(c[1].startswith('/channels/0/pins/') for c in calls))


class WelcomeHttp(FakeHttp):
    def __init__(self, members, status=200):
        FakeHttp.__init__(self); self.members, self.mstatus, self.sent = members, status, []

    def discord(self, path):
        if '/members?limit' in path:
            return (self.mstatus, json.dumps(self.members).encode(), {})
        if path.startswith('/guilds/1?with_counts'):
            return 200, json.dumps({'approximate_member_count': 42}).encode(), {}
        if path.endswith('/channels'):
            return 200, json.dumps([{'id': 'w', 'name': '👋┃welcome', 'type': 0}]).encode(), {}
        return FakeHttp.discord(self, path)


class Welcome(unittest.TestCase):
    def setUp(self):
        self.state = Path(tempfile.mkdtemp()) / 'w.json'

    def m(self, uid, hours_ago, bot=False):
        return {'user': {'id': uid, 'username': 'user' + uid, 'bot': bot}, 'joined_at': iso(NOW - dt.timedelta(hours=hours_ago))}

    def go(self, h):
        sent = []
        W.main(now=NOW, env={'DISCORD_BOT_TOKEN': 'b'}, http=h, state_path=self.state,
               render=lambda page, name: '/tmp/x.png', send=lambda body, files: sent.append((body, files)))
        return sent

    def test_first_run_sets_starting_point(self):
        self.assertEqual(self.go(WelcomeHttp([self.m('1', 5)])), [])
        self.assertTrue(json.loads(self.state.read_text())['since'])

    def test_new_members_get_cards_once(self):
        self.state.write_text(json.dumps({'since': iso(NOW - dt.timedelta(hours=2))}))
        members = [self.m('1', 5), self.m('2', 1), self.m('3', 0.5), self.m('9', 0.2, bot=True)]
        sent = self.go(WelcomeHttp(members))
        self.assertEqual([b['content'] for b, _ in sent], ['👋 Welcome <@2>!', '👋 Welcome <@3>!'])
        self.assertEqual(sent[0][1][0][0], 'welcome-41.png')                     # member numbers 41 and 42
        self.assertEqual(self.go(WelcomeHttp(members)), [])

    def test_missing_intent_is_a_note(self):
        self.state.write_text(json.dumps({'since': iso(NOW - dt.timedelta(hours=2))}))
        self.assertEqual(self.go(WelcomeHttp([], status=403)), [])


if __name__ == '__main__':
    unittest.main()
