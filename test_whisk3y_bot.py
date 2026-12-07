import unittest

import whisk3y_bot as B

G, OWNER, ME, MAIN = 'g', 'owner', 'whisk', 'mainbot'


class Api:
    """A tiny fake Discord: one guild, a few channels, messages per channel."""
    def __init__(self, chans, msgs=None, me=ME):
        self.chans, self.msgs, self.me, self.calls = chans, msgs or {}, me, []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me/guilds': return [{'id': G}]
        if path == '/users/@me': return {'id': self.me}
        if path == '/guilds/%s/channels' % G:
            if method == 'POST':
                c = dict(body, id='new'); self.chans.append(c); return c
            return self.chans
        if method == 'GET' and '/messages' in path:
            return self.msgs.get(path.split('/')[2], [])
        if method == 'POST' and path.endswith('/messages'):
            m = {'id': str(900 + len(self.calls)), 'author': {'id': self.me}, 'content': body.get('content', '')}
            self.msgs.setdefault(path.split('/')[2], []).insert(0, m); return m
        return {}


def admin(): return {'id': 'adm', 'name': B.ADMIN_SECTION, 'type': 4}


class Channel(unittest.TestCase):
    def test_creates_private_channel_in_admin(self):
        main = Api([admin()], me=MAIN)
        gid, ch = B.ensure_channel(main, ME, OWNER)
        body = [c for c in main.calls if c[0] == 'POST'][0][2]
        self.assertEqual((body['name'], body['parent_id']), (B.CHANNEL, 'adm'))
        ow = {o['id']: o for o in body['permission_overwrites']}
        self.assertEqual(ow[G]['deny'], str(B.VIEW))
        self.assertTrue(int(ow[ME]['allow']) & B.SEND and int(ow[OWNER]['allow']) & B.VIEW and int(ow[MAIN]['allow']) & B.SEND)

    def test_reuses_existing(self):
        main = Api([admin(), {'id': 'w', 'name': '🥃┃whisk3y', 'type': 0}], me=MAIN)
        self.assertEqual(B.ensure_channel(main, ME, OWNER)[1]['id'], 'w')
        self.assertFalse(any(c[0] == 'POST' for c in main.calls))


class Ctx(B.Ctx):
    def __init__(self, main, answers):
        super().__init__({'ANTHROPIC_API_KEY': 'k', 'STARTER_TOKEN': 't'}, main, gh_call=self.fake_gh, ask=self.fake_ask)
        self.answers, self.asked, self.dispatched = list(answers), [], []

    def fake_ask(self, key, model, system, msgs, tools=None, max_tokens=1500):
        self.asked.append(list(msgs))
        return self.answers.pop(0)

    def fake_gh(self, token, method, path, body=None, raw=False):
        if method == 'POST':
            self.dispatched.append((path, body)); return {}
        return {'workflow_runs': [{'status': 'completed'}]}


def text(t): return {'content': [{'type': 'text', 'text': t}], 'stop_reason': 'end_turn'}
def use(name, **inp): return {'content': [{'type': 'tool_use', 'id': 'u1', 'name': name, 'input': inp}], 'stop_reason': 'tool_use'}


class Talk(unittest.TestCase):
    def setUp(self):
        self.ch = {'id': 'w'}
        self.chans = [admin(), {'id': 'w', 'name': '🥃┃whisk3y', 'type': 0, 'parent_id': 'adm'},
                      {'id': 'sb', 'name': '🧠┃sharp-bettors', 'type': 0, 'permission_overwrites': []},
                      {'id': 'pa', 'name': '🤖┃my-assistant', 'type': 0}]
        self.main = Api(self.chans, me=MAIN)

    def run_msg(self, content, answers):
        api = Api(self.chans, {'w': [{'id': '100', 'author': {'id': OWNER}, 'content': content, 'type': 0}]})
        ctx = Ctx(self.main, answers)
        state = {'last_id': '50', 'replies': 0}
        B.tick(api, self.ch, ME, OWNER, ctx, state)
        posts = [c[2]['content'] for c in api.calls if c[0] == 'POST' and c[1].endswith('/messages')]
        return posts, ctx, state

    def test_answers_with_a_tool(self):
        posts, ctx, state = self.run_msg('hide sharp bettors', [use('change_server', kind='private', channel='sharp-bettors'), text('Done, it\'s hidden.')])
        self.assertEqual(posts, ["Done, it's hidden."])
        patch = [c for c in self.main.calls if c[0] == 'PATCH'][0]
        self.assertEqual(patch[1], '/channels/sb')
        self.assertEqual(patch[2]['permission_overwrites'][0], {'id': G, 'type': 0, 'allow': '0', 'deny': str(B.VIEW)})
        self.assertEqual(state['replies'], 1)

    def test_never_touches_the_personal_assistant(self):
        ctx = Ctx(self.main, [])
        self.assertIn('keeps out', B.t_change(ctx, {'kind': 'private', 'channel': 'my-assistant'}))
        self.assertIn('keeps out', B.t_read(ctx, {'channel': 'my-assistant'}))
        self.assertFalse(any(c[0] == 'PATCH' for c in self.main.calls))

    def test_delete_needs_confirmation_and_core_is_safe(self):
        ctx = Ctx(self.main, [])
        self.assertIn('confirm', B.t_change(ctx, {'kind': 'delete', 'channel': 'sharp-bettors'}))
        self.chans.append({'id': 'gr', 'name': '🎓┃graduates', 'type': 0})
        self.assertIn('never deleted', B.t_change(ctx, {'kind': 'delete', 'channel': 'graduates', 'confirmed': True}))
        self.assertFalse(any(c[0] == 'DELETE' for c in self.main.calls))

    def test_do_reply_is_acknowledged_without_the_ai(self):
        posts, ctx, _ = self.run_msg('do 1, 3', [])
        self.assertEqual(ctx.asked, [])
        self.assertIn('#1, #3', posts[0])

    def test_hidden_text_gets_a_one_time_hint(self):
        posts, ctx, state = self.run_msg('', [])
        self.assertIn('Message Content Intent', posts[0])
        self.assertEqual(ctx.asked, [])

    def test_queue_job_and_restart(self):
        posts, ctx, _ = self.run_msg('fix the lottery card and restart free games',
                                     [use('queue_job', description='fix the lottery card'), use('restart', workflow='free games'), text('Queued and started.')])
        self.assertTrue(posts[0].startswith("📝 Job #1 for Whisk3y's next check"))
        self.assertEqual(ctx.dispatched[0][0], '/repos/WhiskeyGinger/free-game-alerts/actions/workflows/free-games.yml/dispatches')
        self.assertEqual(posts[-1], 'Queued and started.')

    def test_watchers_not_started_twice(self):
        ctx = Ctx(self.main, [])
        ctx.gh = lambda token, method, path, body=None, raw=False: {'workflow_runs': [{'status': 'in_progress'}]}
        self.assertIn('already running', B.t_restart(ctx, {'workflow': 'meme radar'}))

    def test_history_roles(self):
        h = B.history([{'author': {'id': ME}, 'content': 'report'}, {'author': {'id': OWNER}, 'content': 'hi'},
                       {'author': {'id': OWNER}, 'content': 'there'}, {'author': {'id': 'x'}, 'content': 'noise'},
                       {'author': {'id': ME}, 'content': 'hello'}], ME, OWNER)
        self.assertEqual(h, [{'role': 'user', 'content': 'hi\nthere'}, {'role': 'assistant', 'content': 'hello'}])


class Owner(unittest.TestCase):
    def test_server_owner_is_used_when_no_variable(self):
        chans = [admin(), {'id': 'w', 'name': '🥃┃whisk3y', 'type': 0}]
        class M(Api):
            def __call__(s, method, path, body=None):
                if path == '/guilds/%s' % G: return {'owner_id': OWNER}
                return Api.__call__(s, method, path, body)
        main = M(chans, me=MAIN)
        api = Api(chans, {'w': [{'id': '100', 'author': {'id': OWNER}, 'content': 'do 2', 'type': 0},
                                {'id': '90', 'author': {'id': ME}, 'content': 'hello'}]})
        B.main(env={'WHISK3Y_BOT_TOKEN': 'x', 'DISCORD_BOT_TOKEN': 'y', 'RUN_MINUTES': '0', 'POLL_SECONDS': '1'},
               api=api, main_api=main, sleep=lambda s: None, ctx=Ctx(main, []))
        self.assertTrue(any(c[0] == 'POST' and 'Got it' in (c[2] or {}).get('content', '') for c in api.calls))


class Start(unittest.TestCase):
    def test_no_token_is_a_quiet_no_op(self):
        self.assertEqual(B.main(env={}), 0)


if __name__ == '__main__':
    unittest.main()
