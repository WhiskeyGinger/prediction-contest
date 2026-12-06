import datetime as dt
import json
import unittest

import assistant as A
import assistant_cal as CAL
import assistant_mail as MAIL

C = A.CT
NOW = dt.datetime(2026, 12, 6, 10, 0, tzinfo=C)   # Sunday

ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
UID:dentist
DTSTART;TZID=America/Chicago:20261206T103000
DTEND;TZID=America/Chicago:20261206T113000
SUMMARY:Dentist
LOCATION:Main St\\, Lawton
END:VEVENT
BEGIN:VEVENT
UID:call
DTSTART:20261206T171500Z
DTEND:20261206T180000Z
SUMMARY:Phone call
END:VEVENT
BEGIN:VEVENT
UID:gym
DTSTART;TZID=America/Chicago:20250106T180000
DTEND;TZID=America/Chicago:20250106T190000
RRULE:FREQ=WEEKLY;BYDAY=MO,WE
EXDATE;TZID=America/Chicago:20261209T180000
SUMMARY:Gym
END:VEVENT
BEGIN:VEVENT
UID:bday
DTSTART;VALUE=DATE:19900308
DTEND;VALUE=DATE:19900309
RRULE:FREQ=YEARLY
SUMMARY:Sis birthday
END:VEVENT
BEGIN:VEVENT
UID:club
DTSTART;TZID=America/Chicago:20260113T190000
RRULE:FREQ=MONTHLY;BYDAY=2TU
SUMMARY:Club night
END:VEVENT
BEGIN:VEVENT
UID:gone
DTSTART;TZID=America/Chicago:20261207T090000
SUMMARY:Cancelled thing
STATUS:CANCELLED
END:VEVENT
END:VCALENDAR
"""


class FakeDiscord:
    def __init__(self):
        self.channels = [{'id': '10', 'type': 0, 'name': '🎯┃kalshi-picks'},
                         {'id': '11', 'type': 0, 'name': '🩺┃system-status', 'parent_id': '99'}]
        self.files, self.posts, self.created, self.deleted, self.perms = {}, [], None, [], []
        self.next, self.inbox = 1000, []
        self.reacted, self.reactions = [], {}
        self.bot_perms = 8                       # Administrator unless a test says otherwise
        self.refuse_parent = False

    def _id(self):
        self.next += 1; return str(self.next)

    def __call__(self, method, path, body=None):
        if path == '/users/@me': return {'id': 'BOT'}
        if '/reactions/' in path and method == 'PUT': self.reacted.append(path); return {}
        if '/reactions/' in path and method == 'GET': return self.reactions.get(path.split('/messages/')[1].split('/')[0], [])
        if path == '/users/@me/guilds': return [{'id': 'G'}]
        if path == '/guilds/G/channels' and method == 'GET': return self.channels
        if path == '/guilds/G': return {'owner_id': 'OWNER'}
        if path == '/guilds/G/members/BOT': return {'roles': ['R']}
        if path == '/guilds/G/roles': return [{'id': 'G', 'permissions': '0'}, {'id': 'R', 'permissions': str(self.bot_perms)}]
        if path == '/guilds/G/channels' and method == 'POST':
            have = (1 << 53) - 1 if self.bot_perms & 8 else self.bot_perms
            for o in body.get('permission_overwrites', []):          # Discord: can't grant what you don't have
                if int(o['allow']) & ~have or int(o['deny']) & ~have: raise RuntimeError('Discord 403 on POST: 50013 Missing Permissions')
            if self.refuse_parent and body.get('parent_id'): raise RuntimeError('Discord 403 on POST: 50013 Missing Permissions')
            self.created = dict(body, id='C', guild_id='G'); self.channels.append(self.created); return self.created
        if path == '/channels/C' and method == 'PATCH':
            self.created['topic'] = body['topic']; return self.created
        if path.startswith('/channels/C/permissions/'): self.perms.append(body); return {}
        if path.startswith('/channels/C/messages?after='):
            after = int(path.split('after=')[1].split('&')[0])
            return [m for m in self.inbox if int(m['id']) > after]
        if path.startswith('/channels/C/messages/') and method == 'GET':
            mid = path.rsplit('/', 1)[1]
            return {'id': mid, 'attachments': [{'filename': A.STATE_FILE, 'url': 'mem://' + mid}]}
        if path.startswith('/channels/C/messages/') and method == 'DELETE':
            self.deleted.append(path.rsplit('/', 1)[1]); return {}
        if path == '/channels/C/messages' and method == 'POST':
            m = dict(body, id=self._id()); self.posts.append(m); self.inbox.append(dict(m, author={'id': 'BOT'}, type=0)); return m
        if path == '/channels/C/typing': return {}
        raise AssertionError('unexpected %s %s' % (method, path))

    def with_file(self, method, path, body, name, blob):
        mid = path.rsplit('/', 1)[1] if method == 'PATCH' else self._id()
        self.files[mid] = json.loads(blob)
        return {'id': mid}

    def fetch(self, url, headers=None):
        if url.startswith('mem://'): return self.files[url[6:]]
        if 'open-meteo' in url:
            return {'current': {'temperature_2m': 41}, 'daily': {
                'time': [(dt.date(2026, 12, 6) + dt.timedelta(days=i)).isoformat() for i in range(8)],
                'weather_code': [1] * 8, 'temperature_2m_max': [55.4] * 8, 'temperature_2m_min': [30.2, 22.0] + [30] * 6,
                'precipitation_probability_max': [10] * 8, 'wind_speed_10m_max': [12] * 8}}
        if 'weather.gov' in url:
            return {'features': [{'id': 'a1', 'properties': {'id': 'a1', 'event': 'Tornado Warning', 'severity': 'Extreme',
                                                            'status': 'Actual', 'headline': 'Tornado Warning for Comanche County'}}]}
        if 'basketball/nba' in url and '20261206' in url:
            return {'events': [{'id': '1', 'date': '2026-12-07T01:00Z', 'competitions': [{'competitors': [
                {'homeAway': 'home', 'team': {'displayName': 'Oklahoma City Thunder', 'shortDisplayName': 'Thunder'}},
                {'homeAway': 'away', 'team': {'displayName': 'Denver Nuggets', 'shortDisplayName': 'Nuggets'}}],
                'broadcasts': [{'names': ['FanDuel SN']}]}]}]}
        return {'events': [], 'features': []}


def owner_msg(mid, text, **kw):
    return dict({'id': str(mid), 'content': text, 'author': {'id': 'OWNER'}, 'type': 0}, **kw)


def make_ctx(d, **kw):
    env = kw.pop('env', {})
    return A.Ctx(env, fetch=d.fetch, fetch_text=lambda u: ICS, **kw)


class Setup(unittest.TestCase):
    def test_creates_private_channel_and_memory(self):
        d = FakeDiscord()
        ch, owner, mid, state = A.ensure_channel(d, '', 'BOT', d.fetch)
        self.assertEqual(owner, 'OWNER')
        ow = {o['id']: o for o in d.created['permission_overwrites']}
        self.assertEqual(int(ow['G']['deny']) & A.VIEW, A.VIEW)
        self.assertTrue(int(ow['BOT']['allow']) & A.VIEW and int(ow['BOT']['allow']) & A.SEND)
        self.assertEqual(d.created['parent_id'], '99')
        self.assertIn('memory %s' % mid, d.created['topic'])
        self.assertTrue(int(d.perms[0]['allow']) & A.MANAGE_MSG)
        d.files[mid]['todos'].append({'id': 1, 'text': 'x'})
        _, _, mid2, state2 = A.ensure_channel(d, 'OWNER', 'BOT', d.fetch)
        self.assertEqual(mid2, mid); self.assertEqual(state2['todos'][0]['text'], 'x')

    def test_bot_without_admin_only_grants_what_it_has(self):
        d = FakeDiscord()
        d.bot_perms = A.VIEW | A.SEND | A.EMBED | A.HISTORY_PERM | (1 << 4) | (1 << 29)   # + Manage Channels, Webhooks
        d.refuse_parent = True                                                        # and can't manage that category
        A.ensure_channel(d, 'OWNER', 'BOT', d.fetch)
        self.assertNotIn('parent_id', d.created)
        bot = next(o for o in d.created['permission_overwrites'] if o['id'] == 'BOT')
        self.assertEqual(int(bot['allow']), A.VIEW | A.SEND | A.EMBED | A.HISTORY_PERM)

    def test_old_state_gets_new_fields(self):
        d = FakeDiscord()
        _, _, mid, _ = A.ensure_channel(d, 'OWNER', 'BOT', d.fetch)
        d.files[mid] = {'v': 1, 'last_id': '5', 'next_id': 3, 'todos': [], 'reminders': [], 'dates': [], 'notes': [],
                        'history': [], 'briefing_day': '', 'flags': {}}
        _, _, _, st = A.ensure_channel(d, 'OWNER', 'BOT', d.fetch)
        self.assertEqual(st['packages'], []); self.assertEqual(st['mail_uid'], 0)


class Dates(unittest.TestCase):
    def test_monthly_bill_rolls_forward(self):
        e = {'date': '2026-01-31', 'repeat': 'monthly'}
        self.assertEqual(A.next_date(e, dt.date(2026, 2, 5)), dt.date(2026, 2, 28))
        self.assertEqual(A.next_date(e, dt.date(2026, 3, 1)), dt.date(2026, 3, 31))
        self.assertEqual(A.prev_date(e, dt.date(2026, 3, 1)), dt.date(2026, 2, 28))

    def test_yearly_birthday(self):
        self.assertEqual(A.next_date({'date': '1960-03-03', 'repeat': 'yearly'}, dt.date(2026, 12, 6)), dt.date(2027, 3, 3))

    def test_one_off_past(self):
        self.assertIsNone(A.next_date({'date': '2026-12-01', 'repeat': 'none'}, dt.date(2026, 12, 6)))

    def test_reminders_fire_and_repeat(self):
        s = A.blank_state()
        A.run_tool(s, 'add_reminder', {'text': 'trash', 'due': '2026-12-06T09:00', 'repeat': 'weekly'})
        A.run_tool(s, 'add_reminder', {'text': 'vet', 'due': '2026-12-06T09:30'})
        A.run_tool(s, 'add_reminder', {'text': 'later', 'due': '2026-12-08T09:00'})
        self.assertEqual([r['text'] for r in A.due_reminders(s, NOW)], ['trash', 'vet'])
        self.assertEqual(sorted(r['due'] for r in s['reminders']), ['2026-12-08T09:00', '2026-12-13T09:00'])

    def test_paid_covers_recent_unpaid_then_next(self):
        s = A.blank_state(); today = dt.date(2026, 12, 6)
        A.run_tool(s, 'add_date', {'kind': 'bill', 'name': 'Electric', 'date': '2026-11-04', 'repeat': 'monthly'}, today)
        A.run_tool(s, 'mark_paid', {'ids': [1]}, today)                 # Dec 4 was missed: paying now covers it
        self.assertEqual(s['dates'][0]['paid_for'], '2026-12-04')
        A.run_tool(s, 'mark_paid', {'ids': [1]}, today)                 # paying again covers the next one
        self.assertEqual(s['dates'][0]['paid_for'], '2027-01-04')

    def test_same_bill_from_email_updates_not_duplicates(self):
        s = A.blank_state()
        A.run_tool(s, 'add_date', {'kind': 'bill', 'name': 'Electric', 'date': '2026-12-15', 'repeat': 'monthly'})
        A.run_tool(s, 'add_date', {'kind': 'bill', 'name': 'electric', 'date': '2026-12-15', 'repeat': 'monthly',
                                   'amount': '120', 'pay_link': 'https://pay.example.com'})
        self.assertEqual(len(s['dates']), 1)
        self.assertEqual((s['dates'][0]['amount'], s['dates'][0]['pay_link']), ('120', 'https://pay.example.com'))

    def test_packages(self):
        s = A.blank_state()
        A.run_tool(s, 'track_package', {'name': 'Controller', 'number': '1Z999AA1 0123456784'})
        self.assertIn('ups.com', s['packages'][0]['link'])
        A.run_tool(s, 'track_package', {'name': 'Controller', 'number': '1Z999AA10123456784', 'status': 'Out for delivery'})
        self.assertEqual(len(s['packages']), 1); self.assertEqual(s['packages'][0]['status'], 'Out for delivery')
        self.assertIn('usps.com', A.track_link('9400111899223817502346'))


class Calendar(unittest.TestCase):
    def test_events_today_and_week(self):
        start = NOW.replace(hour=0)
        today = CAL.events_between(ICS, start, start + dt.timedelta(days=1), C)
        self.assertEqual([e['title'] for e in today], ['Dentist', 'Phone call'])
        self.assertEqual(today[0]['location'], 'Main St, Lawton')
        self.assertEqual(today[1]['start'].hour, 11)                  # 17:15 UTC = 11:15 AM Central
        week = CAL.events_between(ICS, start, start + dt.timedelta(days=8), C)
        gym = [e['start'].date().isoformat() for e in week if e['title'] == 'Gym']
        self.assertEqual(gym, ['2026-12-07'])                         # Wed Dec 9 skipped (EXDATE); Dec 14 is past the window
        self.assertEqual([e['start'].date().isoformat() for e in week if e['title'] == 'Club night'], ['2026-12-08'])
        self.assertNotIn('Cancelled thing', [e['title'] for e in week])

    def test_yearly_all_day_and_clash(self):
        evs = CAL.events_between(ICS, dt.datetime(2027, 3, 8, tzinfo=C), dt.datetime(2027, 3, 9, tzinfo=C), C)
        self.assertEqual([(e['title'], e['all_day']) for e in evs], [('Sis birthday', True), ('Gym', False)])  # a Monday
        today = CAL.events_between(ICS, NOW.replace(hour=0), NOW.replace(hour=23), C)
        clash = CAL.clashes(today)                                    # dentist runs to 11:30, the call starts 11:15
        self.assertEqual([(a['title'], b['title']) for a, b in clash], [('Dentist', 'Phone call')])
        later = dict(today[1], start=NOW.replace(hour=12), end=NOW.replace(hour=13))
        self.assertEqual(CAL.clashes([today[0], later]), [])


class Mail(unittest.TestCase):
    def test_filter(self):
        self.assertTrue(MAIL.looks_useful('Your OG&E bill is ready', 'OG&E', 'Amount due $120 by Dec 15'))
        self.assertFalse(MAIL.looks_useful('Hey, lunch Friday?', 'friend', 'want to grab lunch'))

    def test_imap_first_run_reads_nothing_old(self):
        class Box:
            def __init__(self, *a): pass
            def login(self, *a): pass
            def select(self, *a, **k): pass
            def uid(self, cmd, *a):
                if cmd == 'search': return 'OK', [b'5 6 7']
                raise AssertionError('should not fetch on first run')
            def logout(self): pass
        self.assertEqual(MAIL.fetch_new('a@gmail.com', 'p', 0, imap=Box), (7, []))

    def test_imap_new_mail(self):
        raw = (b'From: OG&E <bill@oge.com>\r\nSubject: Your bill is ready\r\nDate: Sun, 6 Dec 2026 09:00:00 -0600\r\n'
               b'Content-Type: text/html\r\n\r\n<p>Amount due <b>$120.44</b> by Dec 15.</p><a href="https://oge.com/pay">Pay now</a>')

        class Box:
            def __init__(self, *a): pass
            def login(self, *a): pass
            def select(self, *a, **k): pass
            def uid(self, cmd, *a):
                if cmd == 'search': return 'OK', [b'7 8']
                return 'OK', [(b'8 (BODY[] {1}', raw), b')']
            def logout(self): pass
        last, mails = MAIL.fetch_new('a@gmail.com', 'p', 7, imap=Box)
        self.assertEqual(last, 8)
        self.assertIn('$120.44', mails[0]['text']); self.assertEqual(mails[0]['links'], ['Pay now: https://oge.com/pay'])


class Loop(unittest.TestCase):
    def setUp(self):
        self.d = FakeDiscord()
        self.ch, _, self.mid, self.state = A.ensure_channel(self.d, 'OWNER', 'BOT', self.d.fetch)
        self.state['flags']['setup_posted'] = True

    def tick(self, now=NOW, ctx=None):
        return A.tick(self.d, self.ch, 'OWNER', self.state, now, ctx or make_ctx(self.d))

    def test_briefing_once_a_day(self):
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Electric', 'date': '2026-11-10', 'repeat': 'monthly',
                                            'amount': '120', 'pay_link': 'https://pay.example.com'})
        A.run_tool(self.state, 'add_todo', {'text': 'oil change'})
        A.run_tool(self.state, 'track_package', {'name': 'Controller', 'number': '1Z999AA10123456784'})
        ctx = make_ctx(self.d, env={'GOOGLE_CALENDAR_ICS': 'https://calendar.google.com/x.ics'})
        self.tick(NOW, ctx); self.tick(NOW + dt.timedelta(hours=1), ctx)
        briefs = [p for p in self.d.posts if p.get('embeds') and 'Good morning' in p['embeds'][0]['title']]
        self.assertEqual(len(briefs), 1)
        text = json.dumps(briefs[0], ensure_ascii=False)
        for want in ('55°', 'Electric', '[pay](https://pay.example.com)', 'oil change', 'Thunder vs Nuggets', '7:00 PM',
                     'Dentist', 'Controller'):
            self.assertIn(want, text)

    def test_week_ahead_sunday_evening_only(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.tick(NOW.replace(hour=17))
        self.assertFalse([p for p in self.d.posts if p.get('embeds')])
        ctx = make_ctx(self.d, env={'GOOGLE_CALENDAR_ICS': 'x'})
        self.tick(NOW.replace(hour=18), ctx)
        weeks = [p for p in self.d.posts if p.get('embeds') and 'week ahead' in p['embeds'][0]['title']]
        self.assertEqual(len(weeks), 1)
        self.assertIn('Gym', json.dumps(weeks[0]))

    def test_nudges(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Water', 'date': '2026-12-07', 'repeat': 'monthly',
                                            'pay_link': 'https://water.example.com'}, NOW.date())
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Phone', 'date': '2026-11-05', 'repeat': 'monthly'}, NOW.date())
        ctx = make_ctx(self.d, env={'GOOGLE_CALENDAR_ICS': 'x'})
        self.tick(NOW, ctx)
        texts = [p['content'] for p in self.d.posts]
        self.assertTrue(any('In 30 min: **Dentist**' in t for t in texts))      # 10:30 event
        self.assertTrue(any('Tornado Warning' in t and t.startswith('<@OWNER>') for t in texts))
        self.assertTrue(any('**Phone** was due yesterday' in t for t in texts))   # Dec 5, no payment seen
        self.d.posts.clear()
        self.tick(NOW.replace(hour=18, minute=30), ctx)
        texts = ' '.join(p['content'] for p in self.d.posts)
        self.assertIn('Hard freeze tonight: down to **22°**', texts)
        self.assertIn('**Water** is due tomorrow. Pay here: https://water.example.com', texts)
        self.assertIn('Thunder vs Nuggets starts at 7:00 PM', texts)
        self.d.posts.clear(); self.tick(NOW.replace(hour=18, minute=35), ctx)
        self.assertFalse([p for p in self.d.posts if 'freeze' in p['content'] or 'Water' in p['content']])

    def test_unpaid_warning_morning_after(self):
        self.state['briefing_day'] = '2026-12-08'
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Phone', 'date': '2026-11-07', 'repeat': 'monthly'}, NOW.date())
        self.tick(dt.datetime(2026, 12, 8, 9, 5, tzinfo=C))
        self.assertTrue(any('**Phone** was due yesterday' in p['content'] for p in self.d.posts))
        self.d.posts.clear()
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Gas', 'date': '2026-11-07', 'repeat': 'monthly'}, NOW.date())
        A.run_tool(self.state, 'mark_paid', {'ids': [2]}, dt.date(2026, 12, 7))
        self.tick(dt.datetime(2026, 12, 8, 9, 10, tzinfo=C))
        self.assertFalse(any('Gas' in p['content'] for p in self.d.posts))

    def test_plain_commands_without_ai(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.d.inbox.append(owner_msg(5000, 'todo buy milk'))
        self.tick()
        self.assertEqual(self.state['todos'][0]['text'], 'buy milk')
        self.d.inbox.append(owner_msg(6000, 'done 1'))
        self.tick()
        self.assertEqual(self.state['todos'], [])

    def test_pasted_logins_saved_and_deleted_never_sent_to_ai(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        saved = []
        ctx = make_ctx(self.d, env={'ANTHROPIC_API_KEY': 'k', 'STARTER_TOKEN': 'gh'},
                       save_secret=lambda tok, n, v: saved.append((n, v)),
                       ask=lambda *a, **k: self.fail('logins must not go to the AI'))
        self.d.inbox.append(owner_msg(5000, 'me@gmail.com abcd efgh ijkl mnop'))
        self.tick(ctx=ctx)
        self.assertEqual(saved, [('GMAIL_ADDRESS', 'me@gmail.com'), ('GMAIL_APP_PASSWORD', 'abcdefghijklmnop')])
        self.assertEqual(self.d.deleted, ['5000'])
        self.assertIn('Saved securely', self.d.posts[-1]['content'])
        self.assertEqual(self.state['history'], [])

    def test_setup_message_once(self):
        self.state['flags']['setup_posted'] = False; self.state['briefing_day'] = NOW.date().isoformat()
        self.tick(); self.tick()
        setup = [p for p in self.d.posts if 'Finish setting me up' in p['content']]
        self.assertEqual(len(setup), 1)
        for want in ('console.anthropic.com', 'Secret address in iCal format', 'apppasswords'): self.assertIn(want, setup[0]['content'])

    def test_hidden_text_gets_one_time_intent_notice(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.d.inbox += [owner_msg(5000, ''), owner_msg(5001, '')]
        self.tick()
        self.assertEqual(len([p for p in self.d.posts if 'Message Content Intent' in p['content']]), 1)

    def test_ai_tool_loop_and_memory_fold(self):
        calls = []

        def ask(key, model, system, msgs, tools=None, max_tokens=1500):
            calls.append((system, msgs))
            if 'long-term memory of the user' in system:
                return {'content': [{'type': 'text', 'text': '- has a vet named Dr. Lee'}]}
            if len([c for c in calls if 'long-term' not in c[0]]) == 1:
                return {'stop_reason': 'tool_use', 'content': [{'type': 'tool_use', 'id': 't1', 'name': 'add_reminder',
                                                                'input': {'text': 'call the vet', 'due': '2026-12-08T17:00'}}]}
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Done: Tuesday 5 PM.'}]}
        ctx = make_ctx(self.d, env={'ANTHROPIC_API_KEY': 'k', 'GOOGLE_CALENDAR_ICS': 'x'}, ask=ask)
        self.state['history'] = [{'role': r, 'content': 'm'} for r in ['user', 'assistant'] * 15]
        reply = A.converse(self.state, ctx, 'remind me tuesday 5pm to call the vet', NOW)
        self.assertEqual(reply, 'Done: Tuesday 5 PM.')
        self.assertEqual(self.state['reminders'][0]['due'], '2026-12-08T17:00')
        self.assertIn('Dentist', calls[0][0])                                   # calendar is in the AI's context
        self.assertEqual(self.state['long_memory'], '- has a vet named Dr. Lee')
        self.assertEqual(len(self.state['history']), A.KEEP_RECENT)
        self.assertEqual(self.state['history'][0]['role'], 'user')

    def test_mail_to_bill(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        mails = [{'uid': 8, 'from': 'OG&E', 'subject': 'Bill ready', 'date': '', 'text': 'Amount due $120.44 by Dec 15',
                  'links': ['Pay now: https://oge.com/pay']}]

        def ask(key, model, system, msgs, tools=None, max_tokens=1500):
            if msgs[-1]['role'] == 'user' and isinstance(msgs[-1]['content'], str):
                return {'stop_reason': 'tool_use', 'content': [{'type': 'tool_use', 'id': 'm1', 'name': 'add_date', 'input': {
                    'kind': 'bill', 'name': 'OG&E electric', 'date': '2026-12-15', 'repeat': 'monthly', 'amount': '120.44',
                    'pay_link': 'https://oge.com/pay'}}]}
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': '💵 OG&E electric $120.44 due Dec 15'}]}
        ctx = make_ctx(self.d, env={'ANTHROPIC_API_KEY': 'k', 'GMAIL_ADDRESS': 'a@gmail.com', 'GMAIL_APP_PASSWORD': 'abcd'},
                       ask=ask, mail=lambda a, p, last, **k: (8, mails))
        self.tick(ctx=ctx)
        self.assertEqual(self.state['dates'][0]['pay_link'], 'https://oge.com/pay')
        self.assertEqual(self.state['mail_uid'], 8)
        self.assertTrue(any('From your email' in p['content'] for p in self.d.posts))
        n = len(self.d.posts); self.tick(NOW + dt.timedelta(minutes=2), ctx)     # not again within 5 minutes
        self.assertEqual(len(self.d.posts), n)

    def test_reminder_pings_owner(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        A.run_tool(self.state, 'add_reminder', {'text': 'take the trash out', 'due': '2026-12-06T09:59'})
        self.tick()
        self.assertEqual(self.d.posts[0]['content'], '<@OWNER> ⏰ take the trash out')
        self.assertEqual(self.d.posts[0]['allowed_mentions'], {'users': ['OWNER']})


class Emails(unittest.TestCase):
    def setUp(self):
        self.d = FakeDiscord()
        self.ch, _, _, self.state = A.ensure_channel(self.d, 'OWNER', 'BOT', self.d.fetch)
        self.state['flags']['setup_posted'] = True; self.state['briefing_day'] = NOW.date().isoformat()
        self.sent = []
        self.ctx = make_ctx(self.d, env={'ANTHROPIC_API_KEY': 'k', 'GMAIL_ADDRESS': 'me@gmail.com', 'GMAIL_APP_PASSWORD': 'abcd'},
                            ask=self.ask, send=lambda *a: self.sent.append(a),
                            mail=lambda a, p, last, **k: (last, []))
        self.ctx.cache['mail'] = None
        self.state['mail_at'] = NOW.isoformat()

    def ask(self, key, model, system, msgs, tools=None, max_tokens=1500):
        if isinstance(msgs[-1]['content'], str) and ('email' in msgs[-1]['content'] or 'exam' in msgs[-1]['content']):
            return {'stop_reason': 'tool_use', 'content': [{'type': 'tool_use', 'id': 'e1', 'name': 'draft_email', 'input': {
                'to': 'info@completeeyecare.example', 'subject': 'Appointment request', 'body': 'Hi, I would like an exam. Thanks'}}]}
        return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': "Here's the draft."}]}

    def tick(self, mid, text, now=NOW):
        self.d.inbox.append(owner_msg(mid, text))
        A.tick(self.d, self.ch, 'OWNER', self.state, now, self.ctx)

    def test_draft_needs_check_to_send(self):
        self.tick(5000, 'ask complete eye care for an exam next week')
        drafts = [p for p in self.d.posts if p.get('embeds') and 'Draft email' in p['embeds'][0]['title']]
        self.assertEqual(len(drafts), 1)
        self.assertIn('info@completeeyecare.example', drafts[0]['embeds'][0]['description'])
        self.assertEqual(len(self.d.reacted), 2)                              # ✅ and ❌ added for one tap
        self.assertEqual(self.sent, [])
        self.tick(5001, 'yes')                                                # ambiguous: never sends
        self.assertEqual(self.sent, [])
        self.tick(5002, '✅')
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][2:4], ('info@completeeyecare.example', 'Appointment request'))
        self.assertIn('📤 Sent', self.d.posts[-1]['content'])
        self.assertEqual(self.state['drafts'], [])
        self.assertEqual(self.state['sent_mail'][0]['to'], 'info@completeeyecare.example')

    def test_tap_reaction_to_send_and_cancel(self):
        self.tick(5000, 'email the eye doctor')
        mid = self.state['drafts'][0]['msg']
        self.d.reactions[mid] = [{'id': 'BOT'}]
        A.tick(self.d, self.ch, 'OWNER', self.state, NOW, self.ctx)
        self.assertEqual(self.sent, [])                                      # the bot's own reaction doesn't count
        self.d.reactions[mid] = [{'id': 'BOT'}, {'id': 'OWNER'}]
        A.tick(self.d, self.ch, 'OWNER', self.state, NOW, self.ctx)
        self.assertEqual(len(self.sent), 1)

    def test_cancel(self):
        self.tick(5000, 'email the eye doctor')
        self.tick(5001, 'cancel')
        self.assertEqual((self.sent, self.state['drafts']), ([], []))

    def test_without_gmail_keeps_draft(self):
        self.ctx.gmail = ('', '')
        self.tick(5000, 'email the eye doctor'); self.tick(5001, 'send')
        self.assertEqual(self.sent, []); self.assertEqual(len(self.state['drafts']), 1)
        self.assertIn('Gmail isn', self.d.posts[-1]['content'])

    def test_bad_address_rejected_and_daily_cap(self):
        self.assertIn('error', A.run_tool(self.state, 'draft_email', {'to': 'call them', 'subject': 's', 'body': 'b'}))
        self.state['sent_mail'] = [{'to': 'x@y.com', 'date': NOW.isoformat()}] * A.MAX_SENDS_PER_DAY
        self.tick(5000, 'email the eye doctor'); self.tick(5001, '✅')
        self.assertEqual(self.sent, []); self.assertIn('more than', self.d.posts[-1]['content'])

    def test_old_drafts_expire(self):
        self.state['drafts'] = [{'id': 1, 'to': 'a@b.com', 'subject': 's', 'body': 'b', 'msg': '1', 'created': '2026-12-01T10:00'}]
        A.tick(self.d, self.ch, 'OWNER', self.state, NOW, self.ctx)
        self.assertEqual(self.state['drafts'], [])

    def test_replies_always_read(self):
        raw = b'From: Front Desk <info@eye.example>\r\nSubject: Re: hi\r\n\r\nWe can do Tuesday at 3.'

        class Box:
            def __init__(self, *a): pass
            def login(self, *a): pass
            def select(self, *a, **k): pass
            def uid(self, cmd, *a):
                if cmd == 'search': return 'OK', [b'9']
                return 'OK', [(b'9 (BODY[] {1}', raw), b')']
            def logout(self): pass
        self.assertEqual(MAIL.fetch_new('a@gmail.com', 'p', 8, imap=Box)[1], [])              # not bill-like: skipped
        got = MAIL.fetch_new('a@gmail.com', 'p', 8, imap=Box, always_from={'info@eye.example'})[1]
        self.assertIn('Tuesday at 3', got[0]['text'])

    def test_smtp_send(self):
        calls = []

        class S:
            def __init__(self, host, port, timeout=0): calls.append((host, port))
            def login(self, a, p): calls.append('login')
            def send_message(self, m): calls.append((m['To'], m['Subject'], m.get_content().strip()))
            def quit(self): pass
        MAIL.send('me@gmail.com', 'pw', 'x@y.com', 'Hi', 'Body', smtp=S)
        self.assertEqual(calls, [('smtp.gmail.com', 465), 'login', ('x@y.com', 'Hi', 'Body')])


class Chunks(unittest.TestCase):
    def test_long_reply_split(self):
        parts = A.chunks('word ' * 1000)
        self.assertTrue(all(len(p) <= 1900 for p in parts) and len(parts) == 3)


if __name__ == '__main__':
    unittest.main()
