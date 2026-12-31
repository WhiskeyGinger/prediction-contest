import json
import unittest

import audit
import whisk3y as W

G = 'g'


def ch(cid, name, parent=None, private=False):
    c = {'id': cid, 'name': name, 'type': 0, 'parent_id': parent}
    if private:
        c['permission_overwrites'] = [{'id': G, 'deny': str(W.PRIVATE_VIEW), 'allow': '0'}]
    return c


class Api:
    def __init__(self, chans, msgs=None, everyone_view=True):
        self.chans, self.msgs, self.calls = chans, msgs or {}, []
        self.everyone_view = everyone_view

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me/guilds': return [{'id': G}]
        if path == '/users/@me': return {'id': 'bot'}
        if path.endswith('/channels'): return self.chans
        if path.endswith('/roles'): return [{'id': G, 'permissions': str(W.PRIVATE_VIEW if self.everyone_view else 0)}]
        if '/messages' in path and method == 'GET': return self.msgs.get(path.split('/')[2], [])
        return {}


class Commands(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(W.parse_cmd('do 2'), ('do', [2]))
        self.assertEqual(W.parse_cmd('Do #1, 3 and #4!'), ('do', [1, 3, 4]))
        self.assertEqual(W.parse_cmd('do all'), ('do', 'all'))
        self.assertEqual(W.parse_cmd('skip 2'), ('skip', [2]))
        for t in ('do you know the score?', 'send 3', 'yes', 'remind me to do 2 things', ''):
            self.assertIsNone(W.parse_cmd(t))


class Peek(unittest.TestCase):
    def test_private_channels_are_never_printed(self):
        cat = {'id': 'lab', 'name': 'LAB', 'type': 4, 'permission_overwrites': [{'id': G, 'deny': str(W.PRIVATE_VIEW)}]}
        api = Api([cat, ch('a', '🤖┃my-assistant', 'lab'), ch('p', '🎓┃graduates')],
                  {'a': [{'content': 'SECRET'}], 'p': [{'content': 'hello', 'author': {'username': 'x'}, 'timestamp': '2026-12-07T10:00',
                                                         'components': [{'components': [{'label': '📋 See all', 'url': 'u'}]}]}]})
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            W.peek(api, ['my-assistant', 'graduates'], 5)
        out = buf.getvalue()
        self.assertNotIn('SECRET', out)
        self.assertIn('private channel, not shown', out)
        self.assertIn('[button] 📋 See all → u', out)
        self.assertFalse(any('/channels/a/messages' in c[1] for c in api.calls))

    def test_no_server_wide_view_means_only_allowed_channels_print(self):
        # Odds & Ends: @everyone has no View Channel server-wide, so a channel with no @everyone setting is private.
        pub = ch('p', '🎓┃graduates')
        pub['permission_overwrites'] = [{'id': G, 'allow': str(W.PRIVATE_VIEW), 'deny': '0'}]
        api = Api([pub, ch('x', '📰┃x-feed')], {'p': [{'content': 'hello'}], 'x': [{'content': 'SECRET'}]}, everyone_view=False)
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            W.peek(api, ['graduates', 'x-feed'], 5)
        out = buf.getvalue()
        self.assertIn('hello', out)
        self.assertNotIn('SECRET', out)
        self.assertFalse(any('/channels/x/messages' in c[1] for c in api.calls))

    def test_roles_unreadable_counts_as_private(self):
        self.assertFalse(W.everyone_can_view(lambda *a: (_ for _ in ()).throw(RuntimeError('403')), G))

    def show(self, **m):
        return '\n'.join(W.show(dict({'timestamp': '2026-12-22T17:23:00', 'author': {'username': 'b', 'bot': True}}, **m)))

    def test_new_style_card_is_readable(self):
        card = {'type': 17, 'components': [
            {'type': 9, 'components': [{'type': 10, 'content': '## Headline'}], 'accessory': {'type': 11, 'media': {'url': 'x'}}},
            {'type': 14}, {'type': 10, 'content': 'Source: feed'},
            {'type': 12, 'items': [{}, {}]},
            {'type': 1, 'components': [{'type': 2, 'label': 'Read', 'url': 'https://e.x'}]}]}
        out = self.show(components=[card])
        for want in ('[card]', '## Headline', '(picture: thumbnail)', 'Source: feed', '2 in gallery', '[button] Read → https://e.x'):
            self.assertIn(want, out)
        self.assertNotIn('?', out)                 # used to print "[button] ? → -" for every part of the card
        self.assertNotIn('EMPTY', out)

    def test_card_without_text_is_called_out(self):
        out = self.show(components=[{'type': 17, 'components': [{'type': 10, 'content': ' '}, {'type': 14}]}])
        self.assertIn('EMPTY CARD', out)

    def test_long_card_text_says_it_was_cut(self):
        long = self.show(components=[{'type': 17, 'components': [{'type': 10, 'content': 'x' * 2000}]}])
        self.assertIn('cut here by peek', long)     # a cut number ("$42" of "$42.1K") must not pass as real
        self.assertNotIn('cut here', self.show(components=[{'type': 10, 'content': 'x' * 1500}]))

    def test_old_buttons_and_pin_notice(self):
        row = {'type': 1, 'components': [{'type': 2, 'emoji': {'name': '🎯'}, 'custom_id': 'go'}]}
        self.assertIn('[button] 🎯 → go', self.show(content='hi', components=[row]))
        self.assertIn('(pin notice)', self.show(type=6))
        self.assertNotIn('Message Content Intent', self.show(type=6))
        self.assertIn('Message Content Intent', self.show())


class Inbox(unittest.TestCase):
    def run_inbox(self, msgs, relays=()):
        api = Api([ch('a', '🥃┃whisk3y')], {'a': msgs})
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            W.inbox(api, 'me', relays)
        line = [l for l in buf.getvalue().splitlines() if l.startswith('INBOX_JSON ')][0]
        return json.loads(line[11:])

    def test_only_commands_since_the_last_report(self):
        rep = {'id': '10', 'timestamp': 't', 'author': {'id': 'bot'},
               'embeds': [W.report_embed('hi', ['make x private', 'fix topic', 'turn on y'])]}
        msgs = [{'id': '5', 'author': {'id': 'me'}, 'content': 'do 1'},           # before the report: ignored
                rep,
                {'id': '11', 'author': {'id': 'me'}, 'content': 'my private stuff do 9'},
                {'id': '12', 'author': {'id': 'me'}, 'content': 'do 1, 3'},
                {'id': '13', 'author': {'id': 'me'}, 'content': 'skip 3'},
                {'id': '14', 'author': {'id': 'bot'}, 'content': '✅ #1 done'}]
        out = self.run_inbox(msgs)
        self.assertEqual((out['do'], out['skip'], out['confirmed']), ([], [3], [1]))
        self.assertNotIn('private stuff', json.dumps(out))
        self.assertEqual(len(out['items']), 3)

    def test_jobs_and_confirmations_are_found_behind_the_ping(self):
        tag = '<@123456789012345678> '
        rep = {'id': '10', 'timestamp': 't', 'author': {'id': 'bot'}, 'embeds': [W.report_embed('hi', ['a', 'b'])]}
        bot = lambda i, t: {'id': str(i), 'author': {'id': 'bot'}, 'content': tag + t}
        out = self.run_inbox([rep, bot(11, "📝 Job #3 for Whisk3y's next check: fix x"), bot(12, '📝 Job #4 for: y'),
                              bot(13, '✅ Job #4 done: z'), {'id': '14', 'author': {'id': 'me'}, 'content': 'do all'}, bot(15, '✅ #1 done: a')])
        self.assertEqual(([j['job'] for j in out['jobs']], out['do']), ([3], [2]))

    def test_answers_given_on_the_dashboard_count(self):
        rep = {'id': '10', 'timestamp': 't', 'author': {'id': 'bot'}, 'embeds': [W.report_embed('hi', ['a', 'b'])]}
        say = lambda i, who, t: {'id': str(i), 'author': {'id': who}, 'content': t}
        out = self.run_inbox([rep, say(11, 'main', '💻 Dashboard: do 2'), say(12, 'x', '💻 Dashboard: do 1')], {'main'})
        self.assertEqual(out['do'], [2])

    def test_a_long_report_keeps_every_item(self):
        items = ['Merge repo PR #%d: a fix with a fairly long description of what members will notice after it' % n
                 for n in range(1, 16)]
        e = W.report_embed('x' * 3900, items)
        self.assertGreater(len([f for f in e['fields'] if f['name'] == 'Need your OK']), 1)
        self.assertTrue(all(len(f['value']) <= 1024 for f in e['fields']))
        size = len(e['description']) + len(e['author']['name']) + len(e['footer']['text']) + \
            sum(len(f['name']) + len(f['value']) for f in e['fields'])
        self.assertLessEqual(size, 6000)
        out = self.run_inbox([{'id': '10', 'timestamp': 't', 'author': {'id': 'bot'}, 'embeds': [e]}])
        self.assertEqual(len(out['items']), 15)
        self.assertTrue(out['items'][-1].startswith('**#15** ') and out['items'][-1].endswith('after it'))

    def test_no_report_yet(self):
        self.assertIsNone(self.run_inbox([{'id': '1', 'author': {'id': 'me'}, 'content': 'do 1'}])['report'])


class Security(unittest.TestCase):
    def test_flags_changes_by_others_without_names(self):
        sid = lambda days_ago: str(int((1765000000000 - days_ago * 86400000 - 1420070400000)) << 22)
        log = {'users': [{'id': 'dis', 'username': 'DISBOARD', 'bot': True}, {'id': 'm1', 'username': 'joe'}],
               'webhooks': [{'id': 'h1', 'name': 'sneaky'}],
               'audit_log_entries': [{'id': sid(1), 'user_id': 'owner', 'action_type': 50},
                                     {'id': sid(1), 'user_id': 'm1', 'action_type': 50, 'target_id': 'h1'},
                                     {'id': sid(2), 'user_id': 'dis', 'action_type': 31},
                                     {'id': sid(9), 'user_id': 'm1', 'action_type': 22}]}
        out = audit.security(lambda m, p: log, G, 'owner', 'bot', now=1765000000000)
        self.assertEqual(out['by'], {'owner': 1, 'our bot': 0, 'other bots': 1, 'members': 1})
        self.assertEqual([a['what'] for a in out['alerts']], ['webhook created', 'role changed'])
        self.assertNotIn('joe', json.dumps(out))


class Jobs(unittest.TestCase):
    def test_open_jobs(self):
        b = {'id': 'bot'}
        msgs = [{'id': '1', 'author': b, 'content': "📝 Job #1 for Whisk3y's next check (within 2 hours): fix the lottery card"},
                {'id': '2', 'author': b, 'content': "📝 Job #2 for Whisk3y's next check (within 2 hours): add a topic"},
                {'id': '3', 'author': b, 'content': '✅ Job #1 done: PR #50'},
                {'id': '4', 'author': {'id': 'me'}, 'content': '📝 Job #9: fake from the owner is ignored'}]
        self.assertEqual(W.open_jobs(msgs, 'bot'), [{'job': 2, 'text': 'add a topic'}])
        self.assertIsNone(W.DONE.match('✅ Job #1 done'))          # job confirmations never count as report items

    def test_warning_closes_job_and_item(self):
        b = {'id': 'bot'}
        msgs = [{'id': '1', 'author': b, 'content': '📝 Job #3 for Whisk3y: check #risk-alerts'},
                {'id': '2', 'author': b, 'content': '📝 Job #4 for Whisk3y: fix y'},
                {'id': '3', 'author': b, 'content': '📝 Job #5 for Whisk3y: fix z'},
                {'id': '4', 'author': b, 'content': '✅ ⚠️ Job #3: needs your answer'},   # posted by the old done()
                {'id': '5', 'author': b, 'content': '⚠️ Job #4: needs your answer'}]
        self.assertEqual(W.open_jobs(msgs, 'bot'), [{'job': 5, 'text': 'fix z'}])
        self.assertEqual(W.DONE.match('⚠️ #2: needs a token').group(1), '2')
        self.assertIsNone(W.DONE.match('⚠️ Job #2: x'))

    def test_done_keeps_warning_sign(self):
        api = Api([ch('c1', '🥃┃whisk3y')])
        W.done(api, '⚠️ Job #3: needs your answer')
        W.done(api, '#1 done: x')
        posts = [c[2]['content'] for c in api.calls if c[0] == 'POST']
        self.assertEqual(posts, ['⚠️ Job #3: needs your answer', '✅ #1 done: x'])


class PastedToken(unittest.TestCase):
    def test_whisk3y_token_is_saved_not_chatted(self):
        import assistant as A
        tok = 'MTQ2NDEzMDAwOTIyMzY2MzcxNQ.GaBcDe.' + 'x' * 38
        self.assertIn(('WHISK3Y_BOT_TOKEN', tok, 'Whisk3y bot token'), A.pasted_secrets('here: ' + tok))
        self.assertEqual(A.pasted_secrets('meet at 10.30 on www.example.com'), [])

    def test_assistant_no_longer_answers_for_whisk3y(self):
        import assistant as A
        self.assertFalse(hasattr(A, 'whisk3y_cmd'))


if __name__ == '__main__':
    unittest.main()


class Preview(unittest.TestCase):
    def test_posts_marked_example_with_buttons_no_mentions(self):
        api = Api([ch('a', '🥃┃whisk3y')])
        body = {'content': '', 'embeds': [{'title': 'Token DEMO…pump'}],
                'components': [{'type': 1, 'components': [{'type': 2, 'style': 5, 'label': 'Pump.fun', 'url': 'https://pump.fun/coin/x'}]}]}
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            W.preview(api, json.dumps(body))
        m, path, sent = api.calls[-1]
        self.assertEqual((m, path), ('POST', '/channels/a/messages'))
        self.assertIn('Example only', sent['content'])
        self.assertEqual(sent['allowed_mentions'], {'parse': []})
        self.assertEqual(sent['components'][0]['components'][0]['style'], 5)

    def test_rejects_body_without_embeds(self):
        with self.assertRaises(RuntimeError):
            W.preview(Api([ch('a', '🥃┃whisk3y')]), '{"content":"hi"}')

    def test_components_v2_card(self):
        api = Api([ch('a', '🥃┃whisk3y')])
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            W.preview(api, json.dumps({'flags': 32768, 'components': [{'type': 17, 'components': []}]}))
        sent = api.calls[-1][2]
        self.assertEqual(sent['flags'], 32768)
        self.assertNotIn('content', sent)
        self.assertIn('Example only', sent['components'][0]['content'])
