"""🤖 Personal assistant: a private #my-assistant channel only the owner (and the bot) can see.

Started by the starter in every 15-minute slot; each run stays on for ~14 minutes and checks the channel every few
seconds, so replies come in well under a minute. It:
  * answers anything you write there (Claude API, with web search), and keeps the conversation going,
  * keeps your to-do list, reminders ("remind me Tuesday at 5 to..."), bills, birthdays and other dates,
  * fires reminders on time and @mentions you so your phone buzzes,
  * posts a morning briefing at 7 AM Central: weather for your town, today's reminders, to-dos, bills/dates coming up
    and your teams' games.

Privacy: this repo is public, so NOTHING personal is stored here or printed in the log (only counts). Your lists live in
a JSON file attached to the assistant's own "memory" message inside the private channel (its id is in the channel topic).
First run creates the channel (everyone else denied View Channel) and that memory message by itself.

Secrets: DISCORD_BOT_TOKEN (already there), ANTHROPIC_API_KEY (the AI brain; without it lists/reminders/briefing still
work and plain commands like "todo buy milk", "done 2", "list" are understood). Variables (optional): STATUS_PING_USER_ID
(you), ASSISTANT_MODEL (default claude-sonnet-5-5; set claude-opus-5-5 for the top model at a higher price).
"""
import calendar
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from zoneinfo import ZoneInfo

from health import norm_channel

API = 'https://discord.com/api/v10'
UA = 'DiscordBot (https://github.com/WhiskeyGinger/prediction-contest, 1.0)'
CT = ZoneInfo('America/Chicago')
CHANNEL_KEY = 'my-assistant'
CHANNEL_NAME = '🤖┃my-assistant'
STATE_FILE = 'assistant-memory.json'
TOPIC = '🔒 Only you can see this channel. Talk to me like a person: questions, reminders, to-dos, bills, birthdays. · memory {id}'
TOWN = {'name': 'Indiahoma, OK', 'lat': 34.6187, 'lon': -98.7537}
BRIEF_HOUR = 7
MODEL = 'claude-sonnet-5-5'
HISTORY = 20                     # messages of conversation kept for context
COLOR = 0x2ECC71

VIEW, SEND, EMBED, ATTACH, HISTORY_PERM, REACT = 1 << 10, 1 << 11, 1 << 14, 1 << 15, 1 << 16, 1 << 6
ME_PERMS = VIEW | SEND | EMBED | ATTACH | HISTORY_PERM | REACT

TEAMS = [  # same teams as team-tracker
    ('🏀', 'Thunder', ('Oklahoma City Thunder',), 'basketball/nba', ''),
    ('🏈', 'Sooners football', ('Oklahoma Sooners',), 'football/college-football', '&groups=80'),
    ('🥎', 'Sooners softball', ('Oklahoma Sooners',), 'baseball/college-softball', ''),
    ('🏈', 'Steelers', ('Pittsburgh Steelers',), 'football/nfl', ''),
    ('⚽', 'Bayern', ('Bayern Munich', 'FC Bayern Munich'), 'soccer/ger.1', ''),
    ('⚽', 'Bayern (UCL)', ('Bayern Munich', 'FC Bayern Munich'), 'soccer/uefa.champions', ''),
    ('⚽', 'Bayern (Pokal)', ('Bayern Munich', 'FC Bayern Munich'), 'soccer/ger.dfb_pokal', ''),
]
WMO = {0: '☀️ Clear', 1: '🌤️ Mostly clear', 2: '⛅ Partly cloudy', 3: '☁️ Cloudy', 45: '🌫️ Fog', 48: '🌫️ Freezing fog',
       51: '🌦️ Light drizzle', 53: '🌦️ Drizzle', 55: '🌧️ Heavy drizzle', 56: '🧊 Freezing drizzle', 57: '🧊 Freezing drizzle',
       61: '🌦️ Light rain', 63: '🌧️ Rain', 65: '🌧️ Heavy rain', 66: '🧊 Freezing rain', 67: '🧊 Freezing rain',
       71: '🌨️ Light snow', 73: '🌨️ Snow', 75: '❄️ Heavy snow', 77: '🌨️ Snow grains', 80: '🌦️ Showers', 81: '🌧️ Showers',
       82: '⛈️ Heavy showers', 85: '🌨️ Snow showers', 86: '❄️ Snow showers', 95: '⛈️ Thunderstorms', 96: '⛈️ Storms + hail',
       99: '⛈️ Severe storms + hail'}


def log(*a):
    print(*a, flush=True)   # counts and statuses only, never anything you wrote


# --- Discord ----------------------------------------------------------------------------------------------------------
class Discord:
    def __init__(self, token, opener=urllib.request.urlopen, sleep=time.sleep):
        self.token, self.opener, self.sleep = token, opener, sleep

    def _send(self, method, path, data, ctype):
        for a in range(5):
            headers = {'Authorization': 'Bot ' + self.token, 'User-Agent': UA}
            if ctype: headers['Content-Type'] = ctype
            req = urllib.request.Request(API + path, method=method, data=data, headers=headers)
            try:
                with self.opener(req, timeout=30) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    try: wait = float(json.loads(e.read() or b'{}').get('retry_after', 1))
                    except ValueError: wait = 1.0
                    self.sleep(min(wait, 30)); continue
                if e.code >= 500 and a < 4: self.sleep(2 ** a); continue
                raise RuntimeError('Discord %d on %s %s' % (e.code, method, path.split('?')[0])) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                if a < 4: self.sleep(2 ** a); continue
                raise RuntimeError('Discord unreachable on %s %s' % (method, path.split('?')[0])) from None
        raise RuntimeError('Discord: too many retries')

    def __call__(self, method, path, body=None):
        return self._send(method, path, json.dumps(body).encode() if body is not None else None,
                          'application/json' if body is not None else None)

    def with_file(self, method, path, body, name, blob):
        b = '----assistant' + uuid.uuid4().hex
        pj = dict(body, attachments=[{'id': 0, 'filename': name}])
        data = (('--%s\r\nContent-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json\r\n\r\n' % b).encode()
                + json.dumps(pj).encode() + b'\r\n'
                + ('--%s\r\nContent-Disposition: form-data; name="files[0]"; filename="%s"\r\nContent-Type: application/json\r\n\r\n' % (b, name)).encode()
                + blob + ('\r\n--%s--\r\n' % b).encode())
        return self._send(method, path, data, 'multipart/form-data; boundary=' + b)


def fetch_json(url, opener=urllib.request.urlopen, headers=None):
    req = urllib.request.Request(url, headers=dict({'User-Agent': 'Mozilla/5.0 (OddsEndsAssistant/1.0)'}, **(headers or {})))
    with opener(req, timeout=25) as r:
        return json.loads(r.read().decode())


def chunks(text, size=1900):
    text = (text or '').strip() or '…'
    out = []
    while len(text) > size:
        cut = text.rfind('\n', 0, size)
        if cut < size // 2: cut = text.rfind(' ', 0, size)
        if cut < size // 2: cut = size
        out.append(text[:cut]); text = text[cut:].lstrip()
    return out + [text]


# --- state (kept in the private channel, never in this repo) ------------------------------------------------------------
def blank_state():
    return {'v': 1, 'last_id': '0', 'next_id': 1, 'todos': [], 'reminders': [], 'dates': [], 'notes': [],
            'history': [], 'briefing_day': '', 'flags': {}}


def new_id(state):
    i = state['next_id']; state['next_id'] += 1
    return i


def find_guild_channels(api):
    guilds = api('GET', '/users/@me/guilds')
    best = None
    for g in guilds:
        cs = api('GET', '/guilds/%s/channels' % g['id'])
        if best is None: best = (g['id'], cs)
        if any(norm_channel(c.get('name')) == 'kalshi-picks' for c in cs):
            return g['id'], cs
    return best


def ensure_channel(api, owner, bot_id, clock):
    """(channel, state message id, state). Creates the private channel and its memory message on the first run."""
    gid, chans = find_guild_channels(api)
    if not owner:
        owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    ch = next((c for c in chans if c.get('type') == 0 and norm_channel(c.get('name')) == CHANNEL_KEY), None)
    if not ch:
        status = next((c for c in chans if c.get('type') == 0 and norm_channel(c.get('name')) == 'system-status'), None)
        ch = api('POST', '/guilds/%s/channels' % gid, {
            'name': CHANNEL_NAME, 'type': 0, 'parent_id': (status or {}).get('parent_id'),
            'permission_overwrites': [
                {'id': gid, 'type': 0, 'allow': '0', 'deny': str(VIEW)},                     # @everyone: can't see it
                {'id': owner, 'type': 1, 'allow': str(ME_PERMS), 'deny': '0'},              # you
                {'id': bot_id, 'type': 1, 'allow': str(ME_PERMS), 'deny': '0'}]})           # the bot
        log('Created the private assistant channel.')
    mid = (re.search(r'memory (\d+)', ch.get('topic') or '') or [None, None])[1]
    state = None
    if mid:
        try:
            msg = api('GET', '/channels/%s/messages/%s' % (ch['id'], mid))
            att = next((a for a in msg.get('attachments') or [] if a.get('filename') == STATE_FILE), None)
            state = fetch_json(att['url']) if att else None
        except (RuntimeError, urllib.error.URLError, ValueError, OSError) as e:
            log('Memory message unreadable:', type(e).__name__)
    if state is None:
        state = blank_state()
        msg = api.with_file('POST', '/channels/%s/messages' % ch['id'], {'embeds': [welcome_embed()]}, STATE_FILE,
                            json.dumps(state).encode())
        mid = msg['id']; state['last_id'] = mid
        save_state(api, ch['id'], mid, state)
        api('PATCH', '/channels/%s' % ch['id'], {'topic': TOPIC.format(id=mid)})
        log('Started a fresh memory message.')
    for k, v in blank_state().items():
        state.setdefault(k, v)
    return ch, owner, mid, state


def save_state(api, cid, mid, state):
    api.with_file('PATCH', '/channels/%s/messages/%s' % (cid, mid), {'embeds': [welcome_embed()]}, STATE_FILE,
                  json.dumps(state, separators=(',', ':')).encode())


def welcome_embed():
    return {'title': '🤖 Your personal assistant', 'color': COLOR, 'description': (
        'Only you can see this channel. Just write to me like you would text a person:\n\n'
        '• **Ask anything**: "what\'s a good gift for a 10 year old gamer?"\n'
        '• **Reminders**: "remind me Tuesday at 5pm to call the vet", "every Sunday 8pm remind me to take the trash out"\n'
        '• **To-dos**: "add oil change to my list", "what\'s on my list?", "done with the oil change"\n'
        '• **Bills & dates**: "electric bill is due the 15th every month", "Mom\'s birthday is March 3"\n'
        '• **Notes**: "remember my truck takes 5W-30"\n\n'
        'Every morning at 7 I post your briefing: weather in %s, your day, bills coming up and your teams\' games.\n'
        '_This message is my memory: please don\'t delete it._' % TOWN['name'])}


# --- dates, reminders --------------------------------------------------------------------------------------------------
def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def advance(when, repeat):
    if repeat == 'daily': return when + dt.timedelta(days=1)
    if repeat == 'weekdays':
        when += dt.timedelta(days=1)
        while when.weekday() >= 5: when += dt.timedelta(days=1)
        return when
    if repeat == 'weekly': return when + dt.timedelta(weeks=1)
    if repeat == 'monthly': return add_months(when, 1)
    if repeat == 'yearly': return add_months(when, 12)
    return None


def next_date(entry, today):
    """Next day this bill/birthday/date happens on or after `today`, or None if it is over."""
    try: d = dt.date.fromisoformat(entry['date'])
    except (KeyError, ValueError): return None
    rep = entry.get('repeat') or 'none'
    if rep == 'none': return d if d >= today else None
    if rep == 'monthly':
        c = d
        while c < today: c = add_months(c, 1)
        # keep the original day (e.g. 31st) instead of drifting after a short month
        return c.replace(day=min(d.day, calendar.monthrange(c.year, c.month)[1]))
    if rep == 'yearly':
        for y in (today.year, today.year + 1):
            c = d.replace(year=y, day=min(d.day, calendar.monthrange(y, d.month)[1]))
            if c >= today: return c
    return None


def parse_local(s):
    s = (s or '').strip().replace(' ', 'T')
    w = dt.datetime.fromisoformat(s)
    return w.replace(tzinfo=CT) if w.tzinfo is None else w.astimezone(CT)


def due_reminders(state, now):
    """Pop reminders that are due (repeating ones move to their next time). Returns the fired ones."""
    fired, keep = [], []
    for r in state['reminders']:
        try: when = parse_local(r['due'])
        except (KeyError, ValueError): continue
        if when <= now:
            fired.append(r)
            nxt = advance(when, r.get('repeat'))
            while nxt is not None and nxt <= now: nxt = advance(nxt, r.get('repeat'))
            if nxt is not None: keep.append(dict(r, due=nxt.strftime('%Y-%m-%dT%H:%M')))
        else:
            keep.append(r)
    state['reminders'] = keep
    return fired


def when_text(iso):
    w = parse_local(iso)
    return w.strftime('%a %b %d, %I:%M %p').replace(' 0', ' ')


def summary(state, today):
    """Plain text of everything the assistant is keeping, for the AI and for 'list'."""
    lines = ['TO-DOS:'] + ['  #%d %s' % (t['id'], t['text']) for t in state['todos']] or []
    if not state['todos']: lines.append('  (none)')
    lines.append('REMINDERS:')
    for r in sorted(state['reminders'], key=lambda r: r.get('due', '')):
        lines.append('  #%d %s: %s%s' % (r['id'], when_text(r['due']), r['text'], ' (repeats %s)' % r['repeat'] if r.get('repeat') else ''))
    if not state['reminders']: lines.append('  (none)')
    lines.append('BILLS & DATES:')
    for e in state['dates']:
        n = next_date(e, today)
        lines.append('  #%d %s %s: %s%s%s' % (e['id'], e.get('kind', 'date'), e['name'], n.isoformat() if n else 'past',
                                             ' (%s)' % e['repeat'] if e.get('repeat') not in (None, 'none') else '',
                                             ' $%s' % e['amount'] if e.get('amount') else ''))
    if not state['dates']: lines.append('  (none)')
    lines.append('NOTES:')
    lines += ['  #%d %s' % (n['id'], n['text']) for n in state['notes']] or ['  (none)']
    return '\n'.join(lines)


# --- tools the AI can use ----------------------------------------------------------------------------------------------
TOOLS = [
    {'name': 'add_todo', 'description': 'Add an item to the to-do list.',
     'input_schema': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'complete_todo', 'description': 'Remove finished to-do items by id.',
     'input_schema': {'type': 'object', 'properties': {'ids': {'type': 'array', 'items': {'type': 'integer'}}}, 'required': ['ids']}},
    {'name': 'add_reminder', 'description': 'Schedule a reminder message that pings the user at a time (Central time).',
     'input_schema': {'type': 'object', 'properties': {
         'text': {'type': 'string', 'description': 'what to remind them of, written to them'},
         'due': {'type': 'string', 'description': 'local Central time, YYYY-MM-DDTHH:MM'},
         'repeat': {'type': 'string', 'enum': ['none', 'daily', 'weekdays', 'weekly', 'monthly', 'yearly']}},
         'required': ['text', 'due']}},
    {'name': 'cancel_reminder', 'description': 'Delete reminders by id.',
     'input_schema': {'type': 'object', 'properties': {'ids': {'type': 'array', 'items': {'type': 'integer'}}}, 'required': ['ids']}},
    {'name': 'add_date', 'description': 'Track a bill, birthday, anniversary, renewal or other date. Shown in the morning '
                                        'briefing for the week before and on the day.',
     'input_schema': {'type': 'object', 'properties': {
         'kind': {'type': 'string', 'enum': ['bill', 'birthday', 'anniversary', 'renewal', 'appointment', 'other']},
         'name': {'type': 'string'}, 'date': {'type': 'string', 'description': 'YYYY-MM-DD of the next (or a past) occurrence'},
         'repeat': {'type': 'string', 'enum': ['none', 'monthly', 'yearly']},
         'amount': {'type': 'string', 'description': 'optional amount for bills, e.g. 120.50'}},
         'required': ['kind', 'name', 'date', 'repeat']}},
    {'name': 'remove_date', 'description': 'Stop tracking bills/dates by id.',
     'input_schema': {'type': 'object', 'properties': {'ids': {'type': 'array', 'items': {'type': 'integer'}}}, 'required': ['ids']}},
    {'name': 'save_note', 'description': 'Remember a fact about the user\'s life for later (sizes, preferences, numbers they give).',
     'input_schema': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'remove_note', 'description': 'Forget notes by id.',
     'input_schema': {'type': 'object', 'properties': {'ids': {'type': 'array', 'items': {'type': 'integer'}}}, 'required': ['ids']}},
]
WEB_SEARCH = {'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 3}


def run_tool(state, name, args):
    ids = set(args.get('ids') or [])
    if name == 'add_todo':
        i = new_id(state); state['todos'].append({'id': i, 'text': args['text'][:300]}); return 'added to-do #%d' % i
    if name == 'complete_todo':
        n = len(state['todos']); state['todos'] = [t for t in state['todos'] if t['id'] not in ids]
        return 'removed %d' % (n - len(state['todos']))
    if name == 'add_reminder':
        try: when = parse_local(args['due'])
        except (KeyError, ValueError): return 'error: due must be YYYY-MM-DDTHH:MM'
        rep = args.get('repeat') if args.get('repeat') not in (None, 'none') else None
        i = new_id(state)
        state['reminders'].append({'id': i, 'text': args['text'][:300], 'due': when.strftime('%Y-%m-%dT%H:%M'), 'repeat': rep})
        return 'reminder #%d set for %s' % (i, when_text(when.isoformat()))
    if name == 'cancel_reminder':
        n = len(state['reminders']); state['reminders'] = [r for r in state['reminders'] if r['id'] not in ids]
        return 'removed %d' % (n - len(state['reminders']))
    if name == 'add_date':
        try: dt.date.fromisoformat(args['date'])
        except (KeyError, ValueError): return 'error: date must be YYYY-MM-DD'
        i = new_id(state)
        state['dates'].append({'id': i, 'kind': args.get('kind', 'other'), 'name': args['name'][:120], 'date': args['date'],
                               'repeat': args.get('repeat') or 'none', 'amount': (args.get('amount') or '')[:20]})
        return 'tracking #%d' % i
    if name == 'remove_date':
        n = len(state['dates']); state['dates'] = [e for e in state['dates'] if e['id'] not in ids]
        return 'removed %d' % (n - len(state['dates']))
    if name == 'save_note':
        i = new_id(state); state['notes'].append({'id': i, 'text': args['text'][:500]}); return 'saved note #%d' % i
    if name == 'remove_note':
        n = len(state['notes']); state['notes'] = [x for x in state['notes'] if x['id'] not in ids]
        return 'removed %d' % (n - len(state['notes']))
    return 'unknown tool'


def system_prompt(state, now):
    return (
        'You are the user\'s personal assistant for their personal life, chatting in a private Discord channel only they '
        'can see. They live in %s (Central time) and are German. It is now %s. Their teams: OKC Thunder, Oklahoma Sooners '
        '(football, softball), Pittsburgh Steelers, Bayern Munich. Be warm, direct and brief like a great human assistant '
        'texting back: lead with the answer, short paragraphs or a short list, Discord markdown, no filler. Use the tools to '
        'keep their to-dos, reminders, bills/dates and notes; when they mention something to remember or a time, act on it '
        'and confirm in one line (resolve "Tuesday", "tomorrow", "in 2 hours" to an exact local time; default 9:00 AM if '
        'only a day is given). Use web search for anything current (prices, news, hours, scores, weather beyond today). '
        'For money, legal or health questions give useful facts and say when a professional should weigh in.\n\n'
        'What you are keeping for them right now:\n%s' % (TOWN['name'], now.strftime('%A %B %d %Y, %I:%M %p'),
                                                         summary(state, now.date())))


def ask_claude(key, model, system, messages, opener=urllib.request.urlopen, tools=None):
    body = {'model': model, 'max_tokens': 1500, 'system': system, 'messages': messages, 'tools': tools or TOOLS}
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', method='POST', data=json.dumps(body).encode(),
                                 headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    with opener(req, timeout=120) as r:
        return json.loads(r.read().decode())


def converse(state, key, model, user_content, now, ask=ask_claude):
    """Run one exchange with Claude (tool loop). Returns the reply text; updates state lists and history."""
    msgs = [dict(m) for m in state['history']] + [{'role': 'user', 'content': user_content}]
    tools = TOOLS + [WEB_SEARCH]
    text = ''
    for _ in range(6):
        try:
            res = ask(key, model, system_prompt(state, now), msgs, tools=tools)
        except urllib.error.HTTPError as e:
            if e.code == 400 and WEB_SEARCH in tools:          # web search not available on this key/model: go without
                tools = TOOLS; continue
            if e.code in (401, 403): return '🔑 My AI key was refused. Check the ANTHROPIC_API_KEY secret.'
            if e.code == 400: return '⚠️ The AI couldn\'t read that one (error 400). Try saying it another way.'
            return '⚠️ My AI brain is busy right now (error %d). I\'ll be fine in a minute, try again.' % e.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return '⚠️ Couldn\'t reach my AI brain just now. Try again in a minute.'
        content = res.get('content') or []
        text = '\n'.join(b.get('text', '') for b in content if b.get('type') == 'text').strip()
        uses = [b for b in content if b.get('type') == 'tool_use']
        if res.get('stop_reason') != 'tool_use' or not uses:
            break
        msgs.append({'role': 'assistant', 'content': content})
        msgs.append({'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': b['id'],
                                                  'content': run_tool(state, b['name'], b.get('input') or {})} for b in uses]})
    text = text or '👍'
    plain_user = user_content if isinstance(user_content, str) else ' '.join(
        b.get('text', '[image]') if b.get('type') == 'text' else '[image]' for b in user_content)
    state['history'] = (state['history'] + [{'role': 'user', 'content': plain_user[:2000]},
                                            {'role': 'assistant', 'content': text[:2000]}])[-HISTORY:]
    return text


def plain_commands(state, text, today):
    """No AI key: understand a few plain commands so the lists still work."""
    t = text.strip(); low = t.lower()
    m = re.match(r'(?:todo|add)\s+(.+)', t, re.I)
    if m: return '✅ ' + run_tool(state, 'add_todo', {'text': m.group(1)})
    m = re.match(r'done\s+([\d ,]+)$', low)
    if m: return '✅ ' + run_tool(state, 'complete_todo', {'ids': [int(x) for x in re.findall(r'\d+', m.group(1))]})
    if low in ('list', 'todo', 'todos', 'show', 'status'): return '```\n%s\n```' % summary(state, today)
    return None


# --- morning briefing ---------------------------------------------------------------------------------------------------
def weather(fetch=fetch_json):
    u = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&current=temperature_2m,weather_code,wind_speed_10m'
         '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max'
         '&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=America%%2FChicago&forecast_days=1') % (TOWN['lat'], TOWN['lon'])
    try:
        d = fetch(u); day = d['daily']
        return '%s · high **%d°**, low %d° · rain %d%% · wind up to %d mph (now %d°)' % (
            WMO.get(day['weather_code'][0], '🌡️'), round(day['temperature_2m_max'][0]), round(day['temperature_2m_min'][0]),
            day['precipitation_probability_max'][0] or 0, round(day['wind_speed_10m_max'][0]), round(d['current']['temperature_2m']))
    except Exception as e:
        log('weather unavailable:', type(e).__name__)
        return 'Weather unavailable right now.'


def team_games(today, fetch=fetch_json):
    out, seen = [], set()
    for icon, label, names, path, extra in TEAMS:
        try:
            board = fetch('https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard?dates=%s%s' % (path, today.strftime('%Y%m%d'), extra))
        except Exception:
            continue
        for ev in board.get('events') or []:
            comp = (ev.get('competitions') or [{}])[0]; teams = comp.get('competitors') or []
            mine = [c for c in teams if (c.get('team') or {}).get('displayName') in names]
            if not mine or len(teams) != 2 or ev.get('id') in seen: continue
            seen.add(ev.get('id'))
            opp = [c for c in teams if c is not mine[0]][0]
            try: start = dt.datetime.fromisoformat(ev['date'].replace('Z', '+00:00')).astimezone(CT)
            except (KeyError, ValueError): continue
            if start.date() != today: continue
            tv = ', '.join(n for b in comp.get('broadcasts') or [] for n in b.get('names') or [])[:40]
            out.append((start, '%s %s %s %s · %s%s' % (icon, label, 'vs' if mine[0].get('homeAway') == 'home' else '@',
                                                     (opp.get('team') or {}).get('shortDisplayName', '?'),
                                                     start.strftime('%I:%M %p').lstrip('0'), ' · 📺 ' + tv if tv else '')))
    return [t for _, t in sorted(out)]


def briefing(state, now, fetch=fetch_json):
    today = now.date()
    days = {0: 'today', 1: 'tomorrow'}
    rem = [r for r in sorted(state['reminders'], key=lambda r: r['due']) if parse_local(r['due']).date() == today]
    upcoming = []
    for e in state['dates']:
        n = next_date(e, today)
        if n and (n - today).days <= 7:
            icon = {'bill': '💵', 'birthday': '🎂', 'anniversary': '💍', 'renewal': '🔁', 'appointment': '📅'}.get(e.get('kind'), '📌')
            upcoming.append((n, '%s **%s**%s · %s' % (icon, e['name'], ' ($%s)' % e['amount'] if e.get('amount') else '',
                                                     days.get((n - today).days, n.strftime('%a %b %d').replace(' 0', ' ')))))
    fields = [{'name': '🌤️ Weather in ' + TOWN['name'], 'value': weather(fetch), 'inline': False}]
    fields.append({'name': '⏰ Today', 'value': '\n'.join('%s · %s' % (parse_local(r['due']).strftime('%I:%M %p').lstrip('0'), r['text'])
                                                       for r in rem)[:1000] or 'Nothing scheduled.', 'inline': False})
    fields.append({'name': '💵 Bills & dates (next 7 days)', 'value': '\n'.join(t for _, t in sorted(upcoming))[:1000] or 'Nothing due.', 'inline': False})
    todos = state['todos']
    fields.append({'name': '✅ To-do (%d)' % len(todos), 'value': '\n'.join('• ' + t['text'] for t in todos[:8])[:1000]
                   + ('\n…and %d more' % (len(todos) - 8) if len(todos) > 8 else '') or 'All clear.', 'inline': False})
    games = team_games(today, fetch)
    if games: fields.append({'name': '🏟️ Your teams today', 'value': '\n'.join(games)[:1000], 'inline': False})
    return {'title': '☀️ Good morning · %s' % now.strftime('%A, %B %d').replace(' 0', ' '), 'color': COLOR, 'fields': fields}


# --- main loop ----------------------------------------------------------------------------------------------------------
def image_blocks(msg):
    return [{'type': 'image', 'source': {'type': 'url', 'url': a['url']}} for a in msg.get('attachments') or []
            if (a.get('content_type') or '').startswith('image/')][:3]


def handle(api, ch, owner, state, msg, key, model, now):
    text = (msg.get('content') or '').strip()
    imgs = image_blocks(msg)
    if not text and not imgs:
        if msg.get('attachments') or msg.get('embeds') or msg.get('sticker_items'): return False
        if not state['flags'].get('intent_notice'):
            state['flags']['intent_notice'] = True
            api('POST', '/channels/%s/messages' % ch['id'], {'content': (
                '👋 I can see you wrote something but Discord hides the text from me. One-time fix (30 seconds):\n'
                '1. Open https://discord.com/developers/applications → your Odds & Ends bot → **Bot**\n'
                '2. Turn on **Message Content Intent** → **Save Changes**\n'
                'Until then, start messages with an @mention of me and I can read them.')})
        return True
    text = re.sub(r'<@!?\d+>', '', text).strip()
    if key:
        try: api('POST', '/channels/%s/typing' % ch['id'])
        except RuntimeError: pass
        content = text if not imgs else imgs + [{'type': 'text', 'text': text or 'What is this?'}]
        reply = converse(state, key, model, content, now)
    else:
        reply = plain_commands(state, text, now.date())
        if reply is None:
            reply = ('🧠 My AI brain isn\'t connected yet, so I can only do `todo <thing>`, `done <number>` and `list` for now. '
                     'Add the **ANTHROPIC_API_KEY** secret to the prediction-contest repo and I\'ll answer anything.')
    for i, part in enumerate(chunks(reply)):
        body = {'content': part, 'allowed_mentions': {'parse': []}}
        if i == 0: body['message_reference'] = {'message_id': msg['id'], 'fail_if_not_exists': False}
        api('POST', '/channels/%s/messages' % ch['id'], body)
    return True


def tick(api, ch, owner, state, key, model, now, fetch=fetch_json):
    """One check: reminders, morning briefing, new messages. Returns True when the state changed."""
    changed = False
    for r in due_reminders(state, now):
        api('POST', '/channels/%s/messages' % ch['id'], {'content': '⏰ <@%s> %s' % (owner, r['text'][:1800]),
                                                        'allowed_mentions': {'users': [owner]}})
        changed = True
    if now.hour >= BRIEF_HOUR and state['briefing_day'] != now.date().isoformat():
        state['briefing_day'] = now.date().isoformat(); changed = True
        api('POST', '/channels/%s/messages' % ch['id'], {'content': '<@%s>' % owner, 'embeds': [briefing(state, now, fetch)],
                                                        'allowed_mentions': {'users': [owner]}})
        log('Morning briefing posted.')
    new = api('GET', '/channels/%s/messages?after=%s&limit=50' % (ch['id'], state['last_id'])) or []
    for msg in sorted(new, key=lambda m: int(m['id'])):
        state['last_id'] = msg['id']; changed = True
        if (msg.get('author') or {}).get('id') != owner or msg.get('type') not in (0, 19): continue
        handle(api, ch, owner, state, msg, key, model, now)
    return changed


def main(env=os.environ, api=None, clock=lambda: dt.datetime.now(CT), sleep=time.sleep, fetch=fetch_json):
    token = env.get('DISCORD_BOT_TOKEN', '')
    if not token:
        log('DISCORD_BOT_TOKEN is missing.'); return 1
    key = env.get('ANTHROPIC_API_KEY', '').strip()
    model = (env.get('ASSISTANT_MODEL') or '').strip() or MODEL
    minutes = float(env.get('RUN_MINUTES') or 14)
    poll = float(env.get('POLL_SECONDS') or 8)
    api = api or Discord(token)
    bot_id = api('GET', '/users/@me')['id']
    ch, owner, mid, state = ensure_channel(api, (env.get('OWNER_ID') or '').strip(), bot_id, clock)
    log('Assistant on: AI %s, %d to-dos, %d reminders, %d dates.' % ('connected' if key else 'NOT connected',
        len(state['todos']), len(state['reminders']), len(state['dates'])))
    end = time.monotonic() + minutes * 60
    handled = 0
    while True:
        try:
            if tick(api, ch, owner, state, key, model, clock(), fetch):
                save_state(api, ch['id'], mid, state); handled += 1
        except RuntimeError as e:
            log('Check failed:', str(e)[:120])
        if time.monotonic() + poll >= end: break
        sleep(poll)
    log('Done: %d updates saved.' % handled)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
