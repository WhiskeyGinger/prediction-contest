import datetime as dt
import json
import unittest

import community as C
import protect as P

G, OWNER, ME, MAIN = 'g', 'owner', 'whisk', 'mainbot'


def sid(ms):
    return str((int(ms) - 1420070400000) << 22)


NOW = 1765150000000 / 1000          # 2026-12-07 ~23:26 UTC


class Api:
    def __init__(self, me, routes=None):
        self.me, self.routes, self.calls = me, routes or {}, []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == '/users/@me': return {'id': self.me}
        for (m, p), out in self.routes.items():
            if m == method and path.startswith(p):
                return out(body) if callable(out) else out
        if method == 'POST': return {'id': 'n%d' % len(self.calls)}
        return {}

    def with_file(self, method, path, body, name, blob):
        self.calls.append((method, path, dict(body, file=json.loads(blob))))
        return {'id': 'state1'}


def kit(main, whisk=None, ctx=None):
    k = C.Community(main, whisk or Api(ME), OWNER, ME, G, ctx, log=lambda *a: None, clock=lambda: NOW)
    k.modlog = {'id': 'ml', 'topic': ''}
    k.state_mid = 'state1'
    k.whisk_ch = {'id': 'wc'}
    return k


class Tickets(unittest.TestCase):
    def test_member_message_becomes_private_thread(self):
        msg = {'id': '50', 'type': 0, 'author': {'id': 'm1', 'username': 'joe'}, 'content': 'my alerts stopped'}
        main = Api(MAIN, {('GET', '/channels/sup/messages'): [msg], ('POST', '/channels/sup/threads'): {'id': 'th'}})
        whisk = Api(ME)
        k = kit(main, whisk)
        k.support_ch = {'id': 'sup'}
        k.tickets()
        thread = [c for c in main.calls if c[1] == '/channels/sup/threads'][0][2]
        self.assertEqual((thread['type'], thread['invitable']), (12, False))
        self.assertIn(('PUT', '/channels/th/thread-members/m1', None), main.calls)
        self.assertIn(('PUT', '/channels/th/thread-members/owner', None), main.calls)
        self.assertIn('my alerts stopped', [c for c in main.calls if c[1] == '/channels/th/messages'][0][2]['content'])
        self.assertIn(('DELETE', '/channels/sup/messages/50', None), main.calls)
        self.assertIn('New support ticket', whisk.calls[-1][2]['content'])
        k.tickets()                                          # same message again (e.g. not deleted yet): no second ticket
        self.assertEqual(sum(1 for c in main.calls if c[1] == '/channels/sup/threads'), 1)

    def test_bots_owner_and_handled_are_skipped(self):
        msgs = [{'id': '1', 'type': 0, 'author': {'id': 'b', 'bot': True}, 'content': 'intro'},
                {'id': '2', 'type': 0, 'author': {'id': OWNER}, 'content': 'note'},
                {'id': '3', 'type': 0, 'author': {'id': 'm'}, 'content': 'x', 'reactions': [{'me': True}]}]
        main = Api(MAIN, {('GET', '/channels/sup/messages'): msgs})
        k = kit(main)
        k.support_ch = {'id': 'sup'}
        k.tickets()
        self.assertFalse(any(c[1].endswith('/threads') for c in main.calls))


class Ctx:
    key, model = 'k', 'm'

    def __init__(self, answers): self.answers, self.asked = list(answers), []

    def ask(self, key, model, system, msgs, tools=None, max_tokens=0):
        self.asked.append((system, msgs, tools)); return self.answers.pop(0)


class Ask(unittest.TestCase):
    def setUp(self):
        self.recent = sid(NOW * 1000 - 60000)

    def run_ask(self, msgs, answers, daily=None):
        whisk = Api(ME, {('GET', '/channels/ask/messages'): msgs})
        ctx = Ctx(answers)
        k = kit(Api(MAIN), whisk, ctx)
        if daily is not None: k.ask_daily = daily
        k.ask_ch = {'id': 'ask'}
        k.ask()
        return [c[2] for c in whisk.calls if c[0] == 'POST'], ctx

    def test_answers_once_with_member_tools_only(self):
        q = {'id': self.recent, 'type': 0, 'author': {'id': 'm1'}, 'content': 'what is a paper trade?'}
        posts, ctx = self.run_ask([q], [{'content': [{'type': 'text', 'text': 'A pretend $10 trade.'}], 'stop_reason': 'end_turn'}])
        self.assertEqual(posts[0]['content'], 'A pretend $10 trade.')
        self.assertEqual(posts[0]['message_reference']['message_id'], self.recent)
        self.assertEqual({t['name'] for t in ctx.asked[0][2]}, {'server', 'read_channel', 'results'})
        self.assertIn('never give financial advice', ctx.asked[0][0])

    def test_already_answered_and_old_questions_are_skipped(self):
        old = sid(NOW * 1000 - 3 * 3600 * 1000)
        msgs = [{'id': old, 'type': 0, 'author': {'id': 'm1'}, 'content': 'old q'},
                {'id': self.recent, 'type': 0, 'author': {'id': 'm2'}, 'content': 'q'},
                {'id': sid(NOW * 1000 - 1000), 'author': {'id': ME}, 'content': 'a', 'message_reference': {'message_id': self.recent},
                 'referenced_message': {'author': {'id': 'm2'}}}]
        posts, ctx = self.run_ask(msgs, [])
        self.assertEqual((posts, ctx.asked), ([], []))

    def test_daily_cap(self):
        q = {'id': self.recent, 'type': 0, 'author': {'id': 'm1'}, 'content': 'q'}
        posts, ctx = self.run_ask([q], [], daily=0)
        self.assertIn('answered a lot of questions today', posts[0]['content'])
        self.assertEqual(ctx.asked, [])


class ModLog(unittest.TestCase):
    def test_first_run_only_sets_a_starting_point_then_logs_others(self):
        log = {'audit_log_entries': [{'id': '100', 'user_id': 'x', 'action_type': 22, 'target_id': 'u1'}], 'users': []}
        main = Api(MAIN, {('GET', '/guilds/g/audit-logs'): lambda b: log, ('GET', '/guilds/g/channels'): []})
        k = kit(main)
        k.audit()
        self.assertEqual(k.state['audit_last'], '100')
        self.assertFalse(any(c[1] == '/channels/ml/messages' for c in main.calls))
        log['audit_log_entries'] += [{'id': '101', 'user_id': 'mod', 'action_type': 22, 'target_id': 'u2', 'reason': 'spam'},
                                     {'id': '102', 'user_id': OWNER, 'action_type': 20, 'target_id': 'u3'},
                                     {'id': '103', 'user_id': MAIN, 'action_type': 10, 'target_id': 'c1'}]
        log['users'] = [{'id': 'u2', 'username': 'spammer'}, {'id': 'mod', 'username': 'helper'}]
        k.audit()
        text = [c[2]['content'] for c in main.calls if c[1] == '/channels/ml/messages'][0]
        self.assertEqual(text, '🔨 spammer was banned · by helper · reason: spam')

    def setUp(self):
        import founders                                      # these tests are about the join log, not the promo
        self._cfg, founders.settings = founders.settings, lambda *a: {'open': False, 'rejoin_days': 30}

    def tearDown(self):
        import founders
        founders.settings = self._cfg

    def test_joins_and_leaves_with_account_age(self):
        fresh = sid(NOW * 1000 - 2 * 86400000)
        members = [{'user': {'id': 'a', 'username': 'old'}}, {'user': {'id': fresh, 'username': 'newbie'}}]
        main = Api(MAIN, {('GET', '/guilds/g/members'): lambda b: members})
        k = kit(main)
        k.state['members'] = {'a': 'old', 'gone': 'leaver'}
        k.members()
        text = [c[2]['content'] for c in main.calls if c[1] == '/channels/ml/messages'][0]
        self.assertIn('📥 **newbie** joined · account 2 days old ⚠️ brand-new account', text)
        self.assertIn('📤 **leaver** left', text)
        self.assertIn('2 members now', text)

    def test_no_members_intent_turns_joins_off_quietly(self):
        def boom(b): raise RuntimeError('Discord 403 on GET /guilds/N/members: 50001 Missing Access')
        k = kit(Api(MAIN, {('GET', '/guilds/g/members'): boom}))
        k.members()
        self.assertFalse(k.members_ok)


class Levels(unittest.TestCase):
    def test_xp_one_per_minute_and_level_up(self):
        chans = [{'id': 'cs', 'type': 4, 'name': C.COMMUNITY_SECTION}, {'id': 'gc', 'type': 0, 'name': '💬┃general-chat', 'parent_id': 'cs'}]
        base = NOW * 1000 - 3600 * 1000
        msgs = [{'id': sid(base + i * 30000), 'type': 0, 'author': {'id': 'm1', 'username': 'joe'}} for i in range(60)]
        main = Api(MAIN, {('GET', '/guilds/g/channels'): chans, ('GET', '/channels/gc/messages'): msgs, ('GET', '/guilds/g/roles'): []})
        k = kit(main)
        k.state['chan_last'] = {'gc': '0'}
        k.state['xp'] = {'m1': {'xp': 0, 't': 0, 'lvl': 0}}
        k.levels()
        self.assertEqual(k.state['xp']['m1']['xp'], 30)               # 60 messages 30 s apart = 30 minutes = 30 XP
        self.assertEqual(k.state['xp']['m1']['lvl'], 25)
        self.assertTrue(any(c[1] == '/guilds/g/roles' and c[0] == 'POST' and c[2]['name'] == '💬 Chatter' for c in main.calls))
        shout = [c[2] for c in main.calls if c[1] == '/channels/gc/messages' and c[0] == 'POST'][0]
        self.assertIn('💬 Chatter', shout['content'])
        self.assertEqual(shout['allowed_mentions'], {'users': ['m1']})

    def test_level_for(self):
        self.assertIsNone(C.level_for(3))
        self.assertEqual(C.level_for(150)[1], '⭐ Regular')


class Poll(unittest.TestCase):
    def test_monday_poll_once_a_week(self):
        monday = dt.datetime(2026, 12, 7, 11, 0, tzinfo=C.CT).timestamp()
        chans = [{'id': 'sg', 'type': 0, 'name': '💡┃suggestions'}]
        main = Api(MAIN, {('GET', '/guilds/g/channels'): chans})
        k = kit(main)
        k.clock = lambda: monday
        k.poll()
        k.poll()
        polls = [c[2] for c in main.calls if c[1] == '/channels/sg/messages']
        self.assertEqual(len(polls), 1)
        self.assertEqual(len(polls[0]['poll']['answers']), len(C.IDEAS))
        self.assertTrue(all(len(a['poll_media']['text']) <= 55 for a in polls[0]['poll']['answers']))


class Invites(unittest.TestCase):
    def test_first_run_seeds_then_credits_inviters_and_gives_roles(self):
        invs = [{'code': 'abc', 'uses': 1, 'inviter': {'id': 'm1', 'username': 'joe'}},
                {'code': 'dis', 'uses': 9, 'inviter': {'id': 'bot', 'bot': True}},
                {'code': 'own', 'uses': 0, 'inviter': {'id': OWNER}}]
        chans = [{'id': 'gc', 'type': 0, 'name': '💬┃general-chat'}]
        main = Api(MAIN, {('GET', '/guilds/g/invites'): lambda b: invs, ('GET', '/guilds/g/channels'): chans, ('GET', '/guilds/g/roles'): []})
        k = kit(main)
        k.invites()
        self.assertEqual(k.state['recruits'], {})
        invs[0]['uses'] = 4; invs[1]['uses'] = 15; invs[2]['uses'] = 5
        k.invites()
        self.assertEqual(k.state['recruits'], {'m1': 3})                     # bots and the owner don't count
        self.assertIn("🔗 joe's invite brought in 3 new members (3 total)", [c[2]['content'] for c in main.calls if c[1] == '/channels/ml/messages'][0])
        self.assertTrue(any(c[0] == 'POST' and c[1] == '/guilds/g/roles' and c[2]['name'] == '🥉 Recruiter' for c in main.calls))
        self.assertIn('🥉 Recruiter', [c[2]['content'] for c in main.calls if c[1] == '/channels/gc/messages'][0])


class WeekCard(unittest.TestCase):
    def test_card_and_caption(self):
        now = dt.datetime(2026, 12, 13, 19, 0, tzinfo=C.CT)
        rows = [{'src': 'kalshi', 'result': 'won', 'pnl': 9.5, 'closed': '2026-12-12T03:00:00+00:00', 'at': '2026-12-11', 'what': 'Lions by 3+', 'cost': 10},
                {'src': 'kalshi', 'result': 'lost', 'pnl': -10, 'closed': '2026-12-10T03:00:00+00:00', 'at': '2026-12-09', 'what': 'Over 45', 'cost': 10},
                {'src': 'meme', 'result': 'won', 'pnl': 5, 'closed': '2026-12-12T00:00:00+00:00', 'at': '2026-12-12', 'what': '$FROG', 'cost': 10},
                {'src': 'kalshi', 'result': 'won', 'pnl': 50, 'closed': '2026-11-01T00:00:00+00:00', 'at': '2026-11-01', 'what': 'old', 'cost': 10}]
        caption, page = C.week_card([r for r in rows if r['src'] == 'kalshi'], [r for r in rows if r['src'] == 'meme'], now, 12)
        self.assertIn('meme signals 1–0, +$4.50', caption)
        self.assertIn('Best call: Lions by 3+ (+$9.50)', caption)
        self.assertIn('Join 12 members', caption)
        self.assertIn('WEEK OF DEC 07', page)
        self.assertIsNone(C.week_card([], [], now))


class Watch(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(C.classify('', 'NVDA'), ('stock', 'NVDA'))
        self.assertEqual(C.classify('stock', 'brk.b'), ('stock', 'BRK.B'))
        self.assertEqual(C.classify('', 'Steelers'), ('team', 'Steelers'))
        self.assertEqual(C.classify('', '$pepe'), ('coin', '$PEPE'))
        addr = '7otYg6BKhyTiSYtrHNx4ESqcMARYw5LcQ7jyW7VUazj3'
        self.assertEqual(C.classify('', addr), ('coin', addr))
        self.assertIsNone(C.classify('', 'ok'))

    def test_commands(self):
        k = kit(Api(MAIN))
        self.assertIn('Following **NVDA**', k.watch_command('m1', 'follow NVDA'))
        self.assertIn('already follow', k.watch_command('m1', 'follow nvda'.upper()))
        k.watch_command('m1', 'follow Steelers')
        self.assertIn('NVDA (stock), Steelers (team)', k.watch_command('m1', 'my list'))
        self.assertIn('Stopped following', k.watch_command('m1', 'unfollow steelers'))
        self.assertIsNone(k.watch_command('m1', 'what does follow mean in trading?'))

    def test_scan_dms_matches_only_in_the_right_channels(self):
        chans = [{'id': 'ib', 'type': 0, 'name': '💼┃insider-buys'}, {'id': 'gc', 'type': 0, 'name': '💬┃general-chat'},
                 {'id': 'ct', 'type': 0, 'name': '⏱️┃crunch-time'}]
        alerts = {'ib': [{'id': '11', 'embeds': [{'title': 'CEO buys $NVDA', 'fields': [{'name': 'Ticker', 'value': 'NVDA'}]}]},
                         {'id': '12', 'content': 'AMD and NVDAX news'}],
                  'ct': [{'id': '21', 'embeds': [{'title': 'Steelers 17 – Ravens 14, 2:00 left'}]}],
                  'gc': [{'id': '31', 'content': 'I love NVDA'}]}
        routes = {('GET', '/guilds/g/channels'): chans}
        for cid, ms in alerts.items():
            routes[('GET', '/channels/%s/messages' % cid)] = ms
        whisk = Api(ME, {('POST', '/users/@me/channels'): {'id': 'dm1'}})
        k = kit(Api(MAIN, routes), whisk)
        k.state['watch'] = {'m1': [{'k': 'stock', 'v': 'NVDA'}, {'k': 'team', 'v': 'steelers'}]}
        k.state['alert_last'] = {'ib': '0', 'ct': '0', 'gc': '0'}
        k.watch_scan()
        dms = [c[2]['content'] for c in whisk.calls if c[1] == '/channels/dm1/messages']
        self.assertEqual(len(dms), 2)
        self.assertIn('**NVDA** just showed up in <#ib>', dms[0])
        self.assertIn('/g/ib/11', dms[0])
        self.assertIn('**steelers**', dms[1])
        self.assertEqual(k.state['dms']['m1'], 2)

    def test_watch_reply_skips_the_ai(self):
        now = sid(NOW * 1000 - 60000)
        whisk = Api(ME, {('GET', '/channels/ask/messages'): [{'id': now, 'type': 0, 'author': {'id': 'm1'}, 'content': 'follow NVDA'}]})
        ctx = Ctx([])
        k = kit(Api(MAIN), whisk, ctx)
        k.ask_ch = {'id': 'ask'}
        k.ask()
        self.assertEqual(ctx.asked, [])
        self.assertTrue([c for c in whisk.calls if c[0] == 'POST'][0][2]['content'].startswith('👀 Following **NVDA**'))


KPOST = {'embeds': [{'description': 'THE PICK\n> **Not: Indiana Hoosiers wins by over 1.5 — NO at 57¢**\n• Pinnacle says 61%'},
                    {'description': '> **Over 144.5 total points — YES at 51¢**'}]}
KTRADES = [{'label': 'Indiana Hoosiers wins by over 1.5', 'side': 'NO', 'price': 0.57, 'cost': 9.69,
            'opened_at': '2026-12-07T22:52:00+00:00', 'status': 'won', 'pnl': 7.01},
           {'label': 'Over 144.5 total points', 'side': 'YES', 'price': 0.51, 'cost': 10.2,
            'opened_at': '2026-12-07T22:52:00+00:00', 'status': 'open', 'pnl': None}]
POST_MS = dt.datetime(2026, 12, 7, 22, 53, tzinfo=dt.timezone.utc).timestamp() * 1000


class League(unittest.TestCase):
    def test_refs(self):
        self.assertEqual(C.league_refs('kalshi-picks', KPOST), [('kalshi', 'Indiana Hoosiers wins by over 1.5', 'NO', 57),
                                                                ('kalshi', 'Over 144.5 total points', 'YES', 51)])
        g = {'components': [{'components': [{'url': 'https://pump.fun/coin/6S3eH3dMHHspgWDiPZ4wwcWS3dfqYzcEsUbjugUMpump'}]}]}
        self.assertEqual(C.league_refs('graduates', g), [('meme', '6S3eH3dMHHspgWDiPZ4wwcWS3dfqYzcEsUbjugUMpump')])

    def test_resolve_and_table(self):
        refs = C.league_refs('kalshi-picks', KPOST)
        self.assertEqual(C.resolve(refs[0], POST_MS, KTRADES, []), ('won', round(7.01 * 10 / 9.69, 2)))
        self.assertEqual(C.resolve(refs[1], POST_MS, KTRADES, []), ('open', None))
        meme = [{'mint': 'M1', 'at': '2026-12-07T22:52:30+00:00', 'result': 'lost', 'pnl': -3.0}]
        self.assertEqual(C.resolve(('meme', 'M1'), POST_MS, [], meme), ('lost', -3.0))
        league = {'m1': {'100': {'t': POST_MS, 'refs': [list(r) for r in refs]}, '200': {'t': POST_MS, 'refs': [['meme', 'M1']]}}}
        self.assertEqual(C.league_table(league, {'m1': 'joe'}, KTRADES, meme), [('m1', 'joe', 1, 1, 1, round(7.23 - 3.0, 2))])

    def test_scan_adds_target_then_records_tappers_in_time(self):
        mid = sid(NOW * 1000 - 5 * 60000)
        post = dict(KPOST, id=mid)
        chans = [{'id': 'kp', 'type': 0, 'name': '📈┃kalshi-picks'}]
        routes = {('GET', '/guilds/g/channels'): chans, ('GET', '/channels/kp/messages/%s/reactions' % mid):
                  [{'id': 'm1', 'username': 'joe'}, {'id': 'bb', 'bot': True}],
                  ('GET', '/channels/kp/messages'): [post]}
        main = Api(MAIN, routes)
        k = kit(main)
        k.league_scan()
        self.assertTrue(any(c[0] == 'PUT' and '/reactions/' in c[1] for c in main.calls))   # 🎯 added first
        post['reactions'] = [{'me': True, 'emoji': {'name': '🎯'}, 'count': 2}]
        k.league_scan()
        self.assertEqual(list(k.state['league']), ['m1'])
        self.assertEqual(len(k.state['league']['m1'][mid]['refs']), 2)

    def test_late_taps_dont_count(self):
        mid = sid(NOW * 1000 - 90 * 60000)                       # Kalshi window is 60 minutes
        post = dict(KPOST, id=mid, reactions=[{'me': True, 'emoji': {'name': '🎯'}}])
        main = Api(MAIN, {('GET', '/guilds/g/channels'): [{'id': 'kp', 'type': 0, 'name': '📈┃kalshi-picks'}],
                          ('GET', '/channels/kp/messages'): [post]})
        k = kit(main)
        k.league_scan()
        self.assertEqual(k.state['league'], {})

    def test_board_and_my_league(self):
        main = Api(MAIN, {('GET', '/guilds/g/roles'): []})
        k = kit(main)
        k.league_ch = {'id': 'lg'}
        k._ledgers = (NOW, (KTRADES, []))
        k.state['league'] = {'m1': {'100': {'t': POST_MS, 'refs': [list(r) for r in C.league_refs('kalshi-picks', KPOST)]}}}
        k.state['names'] = {'m1': 'joe'}
        k.league_board()
        board = [c[2] for c in main.calls if c[1] == '/channels/lg/messages'][0]
        self.assertIn('🥇 **joe** · 1–0 · +$7.23 · 1 open', board['embeds'][0]['description'])
        self.assertTrue(any(c[0] == 'PUT' and c[1].startswith('/guilds/g/members/m1/roles/') for c in main.calls))
        self.assertIn('**1–0**, +$7.23 on $10 picks, 1 still open', k.league_command('m1', 'my league'))
        self.assertIsNone(k.league_command('m1', 'what is the league?'))


class EmptyChannels(unittest.TestCase):
    def test_empty_league_gets_a_how_to_play_board_once(self):
        main = Api(MAIN, {('POST', '/channels/lg/messages'): {'id': 'b1'}})
        k = kit(main)
        k.league_ch = {'id': 'lg'}
        k._ledgers = (NOW, ([], []))
        k.league_board()
        k.last_board = 0
        k.league_board()
        posts = [c for c in main.calls if c[1].startswith('/channels/lg/messages')]
        self.assertEqual(len(posts), 1)
        self.assertIn('No players yet', posts[0][2]['embeds'][0]['description'])

    def test_first_lesson_right_away_then_sundays(self):
        tuesday = dt.datetime(2026, 12, 8, 14, 0, tzinfo=C.CT).timestamp()
        main = Api(MAIN)
        k = kit(main)
        k.learn_ch = {'id': 'ln'}
        k.clock = lambda: tuesday
        k.lesson(); k.lesson()
        k.clock = lambda: tuesday + 5 * 86400                      # Sunday Dec 13, 2 PM: lesson 2
        k.lesson()
        k.clock = lambda: tuesday + 6 * 86400                      # Monday: nothing
        k.lesson()
        titles = [c[2]['embeds'][0]['title'] for c in main.calls if c[1] == '/channels/ln/messages']
        self.assertEqual(titles, ['📚 Lesson 1 · How to read a token card', titles[1]])
        self.assertIn('Lesson 2', titles[1])


class Lessons(unittest.TestCase):
    def test_one_lesson_each_sunday_in_order(self):
        sunday = dt.datetime(2026, 12, 13, 11, 0, tzinfo=C.CT).timestamp()
        main = Api(MAIN)
        k = kit(main)
        k.learn_ch = {'id': 'ln'}
        k.clock = lambda: sunday
        k.lesson(); k.lesson()
        posts = [c[2] for c in main.calls if c[1] == '/channels/ln/messages']
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]['embeds'][0]['title'], '📚 Lesson 1 · How to read a token card')
        k.clock = lambda: sunday + 7 * 86400
        k.lesson()
        self.assertIn('Lesson 2', [c[2] for c in main.calls if c[1] == '/channels/ln/messages'][1]['embeds'][0]['title'])
        self.assertTrue(all(len(b) <= 4000 and len(t) <= 1024 for _, b, t in C.LESSONS))


class Protect(unittest.TestCase):
    def test_plan_makes_missing_rules_and_skips_kinds_discord_limits(self):
        wanted = P.rules('ml', ['c1'])
        steps = P.plan([{'name': 'Block spam', 'trigger_type': 3}, {'name': '🛡️ Scams', 'trigger_type': 1}], wanted)
        self.assertEqual([(v, r['name']) for v, r in steps],
                         [('keep', '🛡️ Scams'), ('skip', '🛡️ Spam'), ('create', '🛡️ Mention raids'), ('create', '🛡️ Slurs and sexual content')])

    def test_scam_words_and_bot_channels(self):
        scam = P.rules('ml', [])[0]
        self.assertIn('*seed phrase*', scam['trigger_metadata']['keyword_filter'])
        self.assertEqual(scam['actions'][2], {'type': 3, 'metadata': {'duration_seconds': 600}})
        chans = [{'id': 'a', 'type': 0, 'permission_overwrites': [{'id': G, 'deny': str(P.SEND)}]}, {'id': 'b', 'type': 0}]
        self.assertEqual(P.bot_only(chans, G), ['a'])


class ChannelNames(unittest.TestCase):
    def test_member_text_uses_todays_plain_channel_names(self):
        # channels lost their emojis on Dec 18 and #ask-whisk3y became #ask-barkeep: text members read must match
        import inspect
        src = inspect.getsource(C.Community.league_board) + json.dumps(C.LESSONS, ensure_ascii=False)
        self.assertNotIn('┃', src)
        self.assertNotIn('ask-whisk3y', src)
        self.assertIn('#ask-barkeep', src)
        self.assertGreaterEqual(C.BOARD_V, 3)          # the empty league board is edited once with the new text


if __name__ == '__main__':
    unittest.main()
