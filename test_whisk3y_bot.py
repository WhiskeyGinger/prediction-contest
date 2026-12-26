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

    def relay(self, content, answers=(), **msg):
        api = Api(self.chans, {'w': [dict({'id': '100', 'author': {'id': MAIN, 'bot': True}, 'content': content, 'type': 0}, **msg)]})
        ctx = Ctx(self.main, answers)
        ctx.relays = {MAIN}
        B.tick(api, self.ch, ME, OWNER, ctx, {'last_id': '50', 'replies': 0})
        return [c[2]['content'] for c in api.calls if c[0] == 'POST' and c[1].endswith('/messages')], ctx

    def test_dashboard_messages_count_as_the_owner(self):
        posts, ctx = self.relay('💻 Dashboard: how is everything?', [text('All good.')])
        self.assertEqual(posts, ['All good.'])
        self.assertEqual(ctx.asked[0][-1]['role'], 'user'); self.assertNotIn('Dashboard', ctx.asked[0][-1]['content'])
        self.assertIn('#2', self.relay('💻 Dashboard: do 2')[0][0])

    def test_dashboard_jobs_skip_the_ai_and_can_be_cancelled(self):
        posts, ctx = self.relay('💻 Dashboard job: check the welcome card')
        self.assertEqual(ctx.asked, [])
        self.assertTrue(posts[0].startswith('📝 Job #1 for') and posts[0].endswith('check the welcome card'))
        self.assertEqual(self.relay('💻 Dashboard: cancel job 4')[0], ['⚠️ Job #4: cancelled by you.'])
        self.assertTrue(B.W.JOB_DONE.match('⚠️ Job #4: cancelled by you.'))

    def test_ban_from_the_dashboard_goes_through_the_main_bot(self):
        api = Api(self.chans, {'w': [{'id': '100', 'author': {'id': MAIN}, 'content': '💻 Dashboard: ban 12345678901234567', 'type': 0}]})
        ctx = Ctx(self.main, []); ctx.relays = {MAIN}
        B.tick(api, self.ch, ME, OWNER, ctx, {'last_id': '50', 'replies': 0, 'gid': G})
        self.assertIn(('PUT', '/guilds/g/bans/12345678901234567', {'delete_message_seconds': 3600}), self.main.calls)

    def test_nobody_else_can_pose_as_the_dashboard(self):
        for msg in ({'author': {'id': 'member'}}, {'author': {'id': 'otherbot', 'bot': True}}, {'webhook_id': '7'}):
            self.assertEqual(self.relay('💻 Dashboard: delete #graduates', **msg)[0], [])
        self.assertEqual(self.relay('a normal post by the main bot')[0], [])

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


class Posting(unittest.TestCase):
    def setUp(self):
        self.chans = [admin(), {'id': 'w', 'name': 'whisk3y', 'type': 0}, {'id': '777', 'name': 'general-chat', 'type': 0},
                      {'id': '778', 'name': 'my-assistant', 'type': 0}]
        self.main, self.n = Api(self.chans, me=MAIN), 1000
        test = self

        class Chat(Api):
            closed = False

            def __call__(self, method, path, body=None):
                if method == 'POST' and path.endswith('/messages'):
                    if path.split('/')[2] == '777' and self.closed and not any(c[0] == 'PUT' for c in test.main.calls):
                        raise RuntimeError('Discord 403: Missing Permissions')
                    test.n += 1
                    m = {'id': str(test.n), 'author': {'id': ME}, 'content': '<@123456789012345678> ' * (path.split('/')[2] == 'w') + body['content'], 'type': 0}
                    self.calls.append((method, path, body)); self.msgs.setdefault(path.split('/')[2], []).insert(0, m)
                    return m
                return super().__call__(method, path, body)
        self.api, self.state = Chat(self.chans), {'last_id': '0', 'replies': 0}

    def say(self, words, answers):
        self.n += 1
        self.api.msgs.setdefault('w', []).insert(0, {'id': str(self.n), 'author': {'id': OWNER}, 'content': words, 'type': 0})
        self.state['last_id'] = str(self.n - 1)
        real, new = self.api.msgs['w'], [self.api.msgs['w'][0]]
        api = lambda m, p, b=None: new if m == 'GET' and '?after=' in p else self.api(m, p, b)
        ctx = Ctx(self.main, answers)
        ctx.community = getattr(self, 'community', None)
        B.tick(api, {'id': 'w'}, ME, OWNER, ctx, self.state)

    def public(self): return [m['content'] for m in self.api.msgs.get('777', [])]

    def test_draft_then_yes_then_take_down(self):
        self.say('tell everyone the dashboard is live', [use('draft_post', channel='general-chat', text='The dashboard is live!'), text('Have a look.')])
        self.assertEqual(self.public(), [])
        self.assertTrue(any('📣 Draft for <#777>:\nThe dashboard is live!' in m['content'] for m in self.api.msgs['w']))
        self.say('post it', [use('publish_post'), text('Done.')])
        self.assertEqual(self.public(), ['The dashboard is live!'])
        self.say('post it again', [use('publish_post'), text('No draft.')])
        self.assertEqual(len(self.public()), 1)
        self.say('take it down', [use('delete_post'), text('Done.')])
        self.assertEqual([c[:2] for c in self.api.calls if c[0] == 'DELETE'], [('DELETE', '/channels/777/messages/%s' % self.api.msgs['777'][0]['id'])])

    def test_repeating_post_is_saved_only_after_the_yes_and_can_be_ended(self):
        import types
        saves = []
        self.community = types.SimpleNamespace(state={}, state_mid='5', save_state=lambda: saves.append(1))
        self.say('welcome post every monday at 9', [use('draft_post', channel='general-chat', text='Welcome!', every='weekly', day='Monday', time='09:00'), text('ok')])
        self.assertEqual((self.community.state, saves), ({}, []))
        self.assertTrue(any('every Monday at 9:00 AM Central' in m['content'] for m in self.api.msgs['w']))
        self.say('yes', [use('publish_post'), text('ok')])
        p = self.community.state['posts'][0]
        self.assertEqual((p['ch'], p['text'], p['when'], self.public(), len(saves)), ('777', 'Welcome!', 'weekly mon 09:00', [], 1))
        self.say('yes', [use('publish_post'), text('ok')])
        self.assertEqual(len(self.community.state['posts']), 1)
        self.say('stop it', [use('scheduled_posts', stop=1), text('ok')])
        self.assertEqual(self.community.state['posts'], [])

    def test_cannot_draft_and_publish_in_one_go(self):
        self.say('announce it', [use('draft_post', channel='general-chat', text='Hi'), use('publish_post'), text('ok')])
        self.assertEqual(self.public(), [])

    def test_private_channels_are_off_limits_and_nobody_is_pinged(self):
        self.say('x', [use('draft_post', channel='my-assistant', text='Hi'), text('no')])
        self.assertFalse(any('Draft for' in m['content'] for m in self.api.msgs['w']))
        self.say('y', [use('draft_post', channel='general-chat', text='@everyone hi'), text('ok')])
        self.say('post it', [use('publish_post'), text('ok')])
        self.assertEqual([c[2] for c in self.api.calls if c[1] == '/channels/777/messages'][0]['allowed_mentions'], {'parse': []})

    def test_bot_only_channel_lets_only_barkeep_in(self):
        self.api.closed = True
        self.say('y', [use('draft_post', channel='general-chat', text='News'), text('ok')])
        self.say('yes', [use('publish_post'), text('ok')])
        self.assertEqual(self.public(), ['News'])
        self.assertEqual([c[1] for c in self.main.calls if c[0] == 'PUT'], ['/channels/777/permissions/%s' % ME])


class Memory(unittest.TestCase):
    def test_first_run_makes_the_memory_message_and_saves_its_id(self):
        ch = {'id': 'w', 'topic': B.TOPIC}
        api, main = Api([]), Api([], me=MAIN)
        mid, text = B.load_memory(api, main, ch, ME)
        self.assertEqual(text, '')
        patch = [c for c in main.calls if c[0] == 'PATCH'][0]
        self.assertEqual(patch[2]['topic'], B.TOPIC + ' · memory %s' % mid)

    def test_existing_memory_is_read(self):
        class A(Api):
            def __call__(s, method, path, body=None):
                if path == '/channels/w/messages/77':
                    return {'id': '77', 'author': {'id': ME}, 'embeds': [B.memory_embed('- Dec 07: keep #sharp-bettors private')]}
                return Api.__call__(s, method, path, body)
        mid, text = B.load_memory(A([]), Api([], me=MAIN), {'id': 'w', 'topic': 'x · memory 77'}, ME)
        self.assertEqual((mid, text), ('77', '- Dec 07: keep #sharp-bettors private'))

    def test_remember_forget_and_condense(self):
        ctx = Ctx(Api([], me=MAIN), [])
        saved = []
        ctx.save = saved.append
        self.assertEqual(B.t_remember(ctx, {'note': 'keep #sharp-bettors private'}), 'Saved to memory.')
        B.t_remember(ctx, {'note': 'no pings on weekends'})
        self.assertEqual(len(ctx.memory.split('\n')), 2)
        self.assertIn('Forgot 1 line', B.t_forget(ctx, {'match': 'weekends'}))
        self.assertNotIn('weekends', saved[-1])
        ctx.memory = '\n'.join('- old line %d %s' % (i, 'x' * 60) for i in range(80))   # way past MEM_MAX, AI unavailable
        B.t_remember(ctx, {'note': 'newest'})
        self.assertLessEqual(len(ctx.memory), B.MEM_MAX)
        self.assertTrue(ctx.memory.endswith('newest'))

    def test_memory_reaches_the_ai(self):
        self.assertIn('keep #sharp-bettors private', B.system_prompt(B.dt.datetime(2026, 12, 7), '- keep #sharp-bettors private'))

    def test_memory_message_is_not_chat_history(self):
        h = B.history([{'author': {'id': ME}, 'embeds': [B.memory_embed('- x')]}, {'author': {'id': OWNER}, 'content': 'hi'}], ME, OWNER)
        self.assertEqual(h, [{'role': 'user', 'content': 'hi'}])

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
        B.main(env={'WHISK3Y_BOT_TOKEN': 'x', 'DISCORD_BOT_TOKEN': 'y', 'RUN_MINUTES': '0', 'POLL_SECONDS': '1', 'COMMUNITY': 'off'},
               api=api, main_api=main, sleep=lambda s: None, ctx=Ctx(main, []))
        self.assertTrue(any(c[0] == 'POST' and 'Got it' in (c[2] or {}).get('content', '') for c in api.calls))


class Start(unittest.TestCase):
    def test_no_token_is_a_quiet_no_op(self):
        self.assertEqual(B.main(env={}), 0)


if __name__ == '__main__':
    unittest.main()
