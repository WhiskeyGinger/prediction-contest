import datetime as dt
import json
import unittest

import assistant as A

C = A.CT
NOW = dt.datetime(2026, 12, 6, 10, 0, tzinfo=C)   # Sunday


class FakeDiscord:
    """Tiny in-memory Discord: one guild, channels, messages."""
    def __init__(self, with_channel=False):
        self.channels = [{'id': '10', 'type': 0, 'name': '🎯┃kalshi-picks'},
                         {'id': '11', 'type': 0, 'name': '🩺┃system-status', 'parent_id': '99'}]
        self.messages, self.files, self.posts, self.created = {}, {}, [], None
        self.next = 1000
        self.inbox = []

    def _id(self):
        self.next += 1; return str(self.next)

    def __call__(self, method, path, body=None):
        if path == '/users/@me': return {'id': 'BOT'}
        if path == '/users/@me/guilds': return [{'id': 'G'}]
        if path == '/guilds/G/channels' and method == 'GET': return self.channels
        if path == '/guilds/G': return {'owner_id': 'OWNER'}
        if path == '/guilds/G/channels' and method == 'POST':
            self.created = dict(body, id='C'); self.channels.append(self.created); return self.created
        if path == '/channels/C' and method == 'PATCH':
            self.created['topic'] = body['topic']; return self.created
        if path.startswith('/channels/C/messages?after='):
            after = int(path.split('after=')[1].split('&')[0])
            out = [m for m in self.inbox if int(m['id']) > after]; return out
        if path.startswith('/channels/C/messages/') and method == 'GET':
            mid = path.rsplit('/', 1)[1]
            return {'id': mid, 'attachments': [{'filename': A.STATE_FILE, 'url': 'mem://' + mid}]}
        if path == '/channels/C/messages' and method == 'POST':
            m = dict(body, id=self._id()); self.posts.append(m); self.inbox.append(dict(m, author={'id': 'BOT'}, type=0)); return m
        if path == '/channels/C/typing': return {}
        raise AssertionError('unexpected %s %s' % (method, path))

    def with_file(self, method, path, body, name, blob):
        mid = path.rsplit('/', 1)[1] if method == 'PATCH' else self._id()
        self.files[mid] = json.loads(blob)
        return {'id': mid}

    def fetch(self, url):
        if url.startswith('mem://'): return self.files[url[6:]]
        if 'open-meteo' in url:
            return {'current': {'temperature_2m': 41}, 'daily': {'weather_code': [1], 'temperature_2m_max': [55.4],
                    'temperature_2m_min': [30.2], 'precipitation_probability_max': [10], 'wind_speed_10m_max': [12]}}
        if 'basketball/nba' in url:
            return {'events': [{'id': '1', 'date': '2026-12-07T01:00Z', 'competitions': [{'competitors': [
                {'homeAway': 'home', 'team': {'displayName': 'Oklahoma City Thunder', 'shortDisplayName': 'Thunder'}},
                {'homeAway': 'away', 'team': {'displayName': 'Denver Nuggets', 'shortDisplayName': 'Nuggets'}}],
                'broadcasts': [{'names': ['FanDuel SN']}]}]}]}
        return {'events': []}


def owner_msg(mid, text, **kw):
    return dict({'id': str(mid), 'content': text, 'author': {'id': 'OWNER'}, 'type': 0}, **kw)


class Setup(unittest.TestCase):
    def test_creates_private_channel_and_memory(self):
        d = FakeDiscord()
        A.fetch_json = d.fetch
        ch, owner, mid, state = A.ensure_channel(d, '', 'BOT', None)
        self.assertEqual(owner, 'OWNER')
        ow = {o['id']: o for o in d.created['permission_overwrites']}
        self.assertEqual(int(ow['G']['deny']) & A.VIEW, A.VIEW)          # everyone else can't see it
        self.assertTrue(int(ow['OWNER']['allow']) & A.VIEW and int(ow['BOT']['allow']) & A.SEND)
        self.assertEqual(d.created['parent_id'], '99')                    # next to #system-status
        self.assertIn('memory %s' % mid, d.created['topic'])
        # second run finds the same memory
        d.files[mid]['todos'].append({'id': 1, 'text': 'x'})
        _, _, mid2, state2 = A.ensure_channel(d, 'OWNER', 'BOT', None)
        self.assertEqual(mid2, mid); self.assertEqual(state2['todos'][0]['text'], 'x')


class Dates(unittest.TestCase):
    def test_monthly_bill_rolls_forward(self):
        e = {'date': '2026-01-31', 'repeat': 'monthly'}
        self.assertEqual(A.next_date(e, dt.date(2026, 2, 5)), dt.date(2026, 2, 28))
        self.assertEqual(A.next_date(e, dt.date(2026, 3, 1)), dt.date(2026, 3, 31))

    def test_yearly_birthday(self):
        e = {'date': '1960-03-03', 'repeat': 'yearly'}
        self.assertEqual(A.next_date(e, dt.date(2026, 12, 6)), dt.date(2027, 3, 3))

    def test_one_off_past(self):
        self.assertIsNone(A.next_date({'date': '2026-12-01', 'repeat': 'none'}, dt.date(2026, 12, 6)))

    def test_reminders_fire_and_repeat(self):
        s = A.blank_state()
        A.run_tool(s, 'add_reminder', {'text': 'trash', 'due': '2026-12-06T09:00', 'repeat': 'weekly'})
        A.run_tool(s, 'add_reminder', {'text': 'vet', 'due': '2026-12-06T09:30'})
        A.run_tool(s, 'add_reminder', {'text': 'later', 'due': '2026-12-08T09:00'})
        fired = A.due_reminders(s, NOW)
        self.assertEqual([r['text'] for r in fired], ['trash', 'vet'])
        self.assertEqual(sorted(r['due'] for r in s['reminders']), ['2026-12-08T09:00', '2026-12-13T09:00'])


class Loop(unittest.TestCase):
    def setUp(self):
        self.d = FakeDiscord(); A.fetch_json = self.d.fetch
        self.ch, self.owner, self.mid, self.state = A.ensure_channel(self.d, 'OWNER', 'BOT', None)

    def test_briefing_once_a_day_with_weather_bills_and_games(self):
        A.run_tool(self.state, 'add_date', {'kind': 'bill', 'name': 'Electric', 'date': '2026-11-10', 'repeat': 'monthly', 'amount': '120'})
        A.run_tool(self.state, 'add_todo', {'text': 'oil change'})
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW + dt.timedelta(hours=1), self.d.fetch)
        briefs = [p for p in self.d.posts if p.get('embeds')]
        self.assertEqual(len(briefs), 1)
        text = json.dumps(briefs[0], ensure_ascii=False)
        for want in ('55°', 'Electric', 'oil change', 'Thunder vs Nuggets', '7:00 PM'):
            self.assertIn(want, text)

    def test_no_briefing_before_7(self):
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW.replace(hour=6), self.d.fetch)
        self.assertFalse([p for p in self.d.posts if p.get('embeds')])

    def test_plain_commands_without_ai(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.d.inbox.append(owner_msg(5000, 'todo buy milk'))
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        self.assertEqual(self.state['todos'][0]['text'], 'buy milk')
        self.d.inbox.append(owner_msg(6000, 'done 1'))
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        self.assertEqual(self.state['todos'], [])
        self.assertEqual(len([p for p in self.d.posts if p.get('message_reference')]), 2)

    def test_others_and_own_messages_ignored(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.d.inbox.append(dict(owner_msg(5000, 'hi'), author={'id': 'SOMEONE'}))
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        self.assertEqual(self.d.posts, [])
        self.assertEqual(self.state['last_id'], '5000')

    def test_hidden_text_gets_one_time_intent_notice(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        self.d.inbox += [owner_msg(5000, ''), owner_msg(5001, '')]
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        self.assertEqual(len(self.d.posts), 1)
        self.assertIn('Message Content Intent', self.d.posts[0]['content'])

    def test_ai_tool_loop(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        calls = []

        def ask(key, model, system, msgs, tools=None):
            calls.append(msgs)
            if len(calls) == 1:
                return {'stop_reason': 'tool_use', 'content': [
                    {'type': 'tool_use', 'id': 't1', 'name': 'add_reminder',
                     'input': {'text': 'call the vet', 'due': '2026-12-08T17:00'}}]}
            return {'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'Done: Tuesday 5 PM.'}]}
        reply = A.converse(self.state, 'k', A.MODEL, 'remind me tuesday 5pm to call the vet', NOW, ask=ask)
        self.assertEqual(reply, 'Done: Tuesday 5 PM.')
        self.assertEqual(self.state['reminders'][0]['due'], '2026-12-08T17:00')
        self.assertEqual(len(self.state['history']), 2)
        self.assertEqual(calls[1][-1]['content'][0]['type'], 'tool_result')

    def test_reminder_pings_owner(self):
        self.state['briefing_day'] = NOW.date().isoformat()
        A.run_tool(self.state, 'add_reminder', {'text': 'take meds', 'due': '2026-12-06T09:59'})
        A.tick(self.d, self.ch, 'OWNER', self.state, '', A.MODEL, NOW, self.d.fetch)
        self.assertEqual(self.d.posts[0]['content'], '⏰ <@OWNER> take meds')
        self.assertEqual(self.d.posts[0]['allowed_mentions'], {'users': ['OWNER']})


class Chunks(unittest.TestCase):
    def test_long_reply_split(self):
        parts = A.chunks('word ' * 1000)
        self.assertTrue(all(len(p) <= 1900 for p in parts) and len(parts) == 3)


if __name__ == '__main__':
    unittest.main()
