"""🤖 Personal assistant: a private #my-assistant channel only the owner (and the bot) can see.

Started by the starter in every 15-minute slot; each run stays on ~13.5 minutes and checks the channel every few
seconds, so replies come in seconds. It:
  * answers anything you write there (Claude API + web search), keeps the conversation and a long-term memory,
  * keeps your to-dos, reminders, bills (with pay links and "paid" tracking), birthdays, notes and packages,
  * reads your Google Calendar (secret iCal link) and Gmail (app password): bills, payment confirmations,
    shipping updates, appointments and replies to your emails are picked up by themselves,
  * drafts emails for you (e.g. appointment requests) and sends one ONLY after you approve that exact draft (reply ✅ or
    tap the ✅ reaction); at most 10 a day, drafts expire after 48 hours,
  * posts a 7 AM briefing and a Sunday 6 PM week-ahead,
  * nudges you: reminders, events and tip-offs 30 min before, freeze warnings, National Weather Service alerts for your
    town, bills due tomorrow and bills that look unpaid.

Privacy: this repo is public, so NOTHING personal is stored here or printed in the log (only counts). Your lists live in
a JSON file attached to the assistant's "memory" message inside the private channel (its id is in the channel topic).
Logins you paste into the channel (calendar link, Gmail app password, Claude key) are saved as encrypted GitHub secrets
and your message is deleted. It never pays or buys anything, and sends nothing you haven't approved.

Secrets: DISCORD_BOT_TOKEN, ANTHROPIC_API_KEY, GOOGLE_CALENDAR_ICS, GMAIL_ADDRESS, GMAIL_APP_PASSWORD; SECRETS_TOKEN or
STARTER_TOKEN (to save pasted secrets). Variables: STATUS_PING_USER_ID, ASSISTANT_MODEL (default claude-sonnet-5-5).
"""
import calendar
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from zoneinfo import ZoneInfo

import assistant_cal
import assistant_mail
from health import norm_channel
from whisk3y import parse_cmd as whisk3y_cmd

API = 'https://discord.com/api/v10'
UA = 'DiscordBot (https://github.com/WhiskeyGinger/prediction-contest, 1.0)'
CT = ZoneInfo('America/Chicago')
REPO = 'prediction-contest'
CHANNEL_KEY = 'my-assistant'
CHANNEL_NAME = '🤖┃my-assistant'
STATE_FILE = 'assistant-memory.json'
TOPIC = '🔒 Only you can see this channel. Talk to me like a person: questions, reminders, to-dos, bills, birthdays. · memory {id}'
TOWN = {'name': 'Indiahoma, OK', 'lat': 34.6187, 'lon': -98.7537}
BRIEF_HOUR = 7
WEEK_AHEAD = (6, 18)          # Sunday (weekday 6) at 6 PM
BILL_NUDGE_HOUR = 18          # "due tomorrow" heads-up
FREEZE_HOUR, FREEZE_F = 15, 28
MODEL = 'claude-sonnet-5-5'
HISTORY, KEEP_RECENT = 30, 14
MAX_SENDS_PER_DAY = 10
DRAFT_HOURS = 48
EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')
# Only unmistakable approvals count (a plain "yes" could be answering something else, so it never sends an email).
APPROVE_RE = re.compile(r'^\s*(?:✅|☑️|✔️|send|send it|send the email|approve|approved)\s*(?:#?\s*(\d+))?\s*[.!]*\s*$', re.I)
CANCEL_RE = re.compile(r'^\s*(?:❌|✖️|cancel|cancel it|don\'?t send|do not send)\s*(?:#?\s*(\d+))?\s*[.!]*\s*$', re.I)
COLOR = 0x2ECC71

VIEW, SEND, EMBED, ATTACH, HISTORY_PERM, REACT, MANAGE_MSG = 1 << 10, 1 << 11, 1 << 14, 1 << 15, 1 << 16, 1 << 6, 1 << 13
ME_PERMS = VIEW | SEND | EMBED | ATTACH | HISTORY_PERM | REACT
PERM_NAMES = [(VIEW, 'View'), (SEND, 'Send'), (EMBED, 'Embed Links'), (ATTACH, 'Attach Files'), (HISTORY_PERM, 'Read History'),
              (REACT, 'Add Reactions'), (MANAGE_MSG, 'Manage Messages')]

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
KIND_ICON = {'bill': '💵', 'birthday': '🎂', 'anniversary': '💍', 'renewal': '🔁', 'appointment': '📅'}


def log(*a):
    print(*a, flush=True)   # counts and statuses only, never anything you wrote or received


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
                try: why = json.loads(e.read() or b'{}')     # Discord's error code + message (no personal data)
                except Exception: why = {}
                raise RuntimeError('Discord %d on %s %s: %s %s' % (e.code, method, re.sub(r'\d{6,}', 'N', path.split('?')[0]),
                                                                  why.get('code', ''), str(why.get('message', ''))[:80])) from None
            except (urllib.error.URLError, TimeoutError, OSError):
                if a < 4: self.sleep(2 ** a); continue
                raise RuntimeError('Discord unreachable on %s' % method) from None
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
    req = urllib.request.Request(url, headers=dict({'User-Agent': 'OddsEndsAssistant/1.0 (github.com/WhiskeyGinger)'}, **(headers or {})))
    with opener(req, timeout=25) as r:
        return json.loads(r.read().decode())


def fetch_text(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={'User-Agent': 'OddsEndsAssistant/1.0'})
    with opener(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


def chunks(text, size=1900):
    text = (text or '').strip() or '…'
    out = []
    while len(text) > size:
        cut = text.rfind('\n', 0, size)
        if cut < size // 2: cut = text.rfind(' ', 0, size)
        if cut < size // 2: cut = size
        out.append(text[:cut]); text = text[cut:].lstrip()
    return out + [text]


class Ctx:
    """Per-run settings, outside services and short-lived caches (never saved)."""
    def __init__(self, env=None, fetch=fetch_json, fetch_text=fetch_text, ask=None, mail=None, save_secret=None, send=None):
        env = env or {}
        self.key = (env.get('ANTHROPIC_API_KEY') or '').strip()
        self.model = (env.get('ASSISTANT_MODEL') or '').strip() or MODEL
        self.ics = (env.get('GOOGLE_CALENDAR_ICS') or '').strip()
        self.gmail = ((env.get('GMAIL_ADDRESS') or '').strip(), (env.get('GMAIL_APP_PASSWORD') or '').replace(' ', '').strip())
        self.gh_token = (env.get('SECRETS_TOKEN') or env.get('STARTER_TOKEN') or '').strip()
        self.fetch, self.fetch_text = fetch, fetch_text
        self.ask = ask or ask_claude
        self.mail = mail or assistant_mail.fetch_new
        self.send = send or assistant_mail.send
        self.save_secret = save_secret or default_save_secret
        self.cache = {}

    def cached(self, name, seconds, fn, now):
        hit = self.cache.get(name)
        if hit and (now - hit[0]).total_seconds() < seconds: return hit[1]
        try: val = fn()
        except Exception as e:
            log('%s unavailable: %s' % (name, type(e).__name__))
            val = hit[1] if hit else None
        self.cache[name] = (now, val)
        return val


def default_save_secret(token, name, value):
    import practice_channel
    return practice_channel.save_secret(token, REPO, name, value)


# --- state (kept in the private channel, never in this repo) ------------------------------------------------------------
def blank_state():
    return {'v': 2, 'last_id': '0', 'next_id': 1, 'todos': [], 'reminders': [], 'dates': [], 'notes': [], 'packages': [],
            'history': [], 'long_memory': '', 'briefing_day': '', 'week_day': '', 'sent': {}, 'mail_uid': 0,
            'mail_at': '', 'drafts': [], 'sent_mail': [], 'flags': {}}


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


def bot_permissions(api, gid, bot_id):
    """The bot's server-wide permission bits (everything if Administrator); None if Discord won't say."""
    try:
        member = api('GET', '/guilds/%s/members/%s' % (gid, bot_id))
        roles = {r['id']: r for r in api('GET', '/guilds/%s/roles' % gid)}
    except RuntimeError as e:
        log('Could not read the bot\'s permissions:', str(e)[:120]); return None
    perms = int(roles.get(gid, {}).get('permissions', 0))
    for rid in member.get('roles', []):
        perms |= int(roles.get(rid, {}).get('permissions', 0))
    return (1 << 53) - 1 if perms & 8 else perms


def create_private_channel(api, gid, chans, owner, bot_id):
    """Create #my-assistant hidden from everyone but you. Discord only lets the bot hand out permissions it has itself
    (asking for more is a 403), so the bot's entry asks for exactly what it has; if Discord still refuses, simpler
    setups are tried. You are the server owner, so you always see it without an entry of your own."""
    status = next((c for c in chans if c.get('type') == 0 and norm_channel(c.get('name')) == 'system-status'), None)
    have = bot_permissions(api, gid, bot_id)
    want = ME_PERMS | MANAGE_MSG
    mine = want & have if have is not None else VIEW | SEND | EMBED | HISTORY_PERM
    hide = {'id': gid, 'type': 0, 'allow': '0', 'deny': str(VIEW)}                       # @everyone: can't see it
    log('Bot can grant itself: %s; missing: %s' % (
        ', '.join(n for b, n in PERM_NAMES if mine & b) or 'nothing',
        ', '.join(n for b, n in PERM_NAMES if want & b and not mine & b) or 'nothing'))
    tries = []
    for parent in ([status.get('parent_id')] if status and status.get('parent_id') else []) + [None]:
        tries += [(parent, [hide, {'id': bot_id, 'type': 1, 'allow': str(mine), 'deny': '0'}]),
                  (parent, [hide, {'id': bot_id, 'type': 1, 'allow': str(VIEW | SEND | HISTORY_PERM), 'deny': '0'}])]
    last = None
    for n, (parent, perms) in enumerate(tries, 1):
        body = {'name': CHANNEL_NAME, 'type': 0, 'permission_overwrites': perms}
        if parent: body['parent_id'] = parent
        try:
            ch = api('POST', '/guilds/%s/channels' % gid, body)
            log('Channel created on setup %d of %d (%s category).' % (n, len(tries), 'status' if parent else 'no'))
            return ch
        except RuntimeError as e:
            last = e
            log('Setup %d refused: %s' % (n, str(e)[:160]))
    raise RuntimeError('Could not create the private channel: %s' % last)


def ensure_channel(api, owner, bot_id, fetch=None):
    """(channel, owner id, memory message id, state). Creates the private channel and its memory message on the first run."""
    fetch = fetch or fetch_json
    gid, chans = find_guild_channels(api)
    if not owner:
        owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    ch = next((c for c in chans if c.get('type') == 0 and norm_channel(c.get('name')) == CHANNEL_KEY), None)
    if not ch:
        ch = create_private_channel(api, gid, chans, owner, bot_id)
        log('Created the private assistant channel.')
    mid = (re.search(r'memory (\d+)', ch.get('topic') or '') or [None, None])[1]
    state = None
    if mid:
        try:
            msg = api('GET', '/channels/%s/messages/%s' % (ch['id'], mid))
            att = next((a for a in msg.get('attachments') or [] if a.get('filename') == STATE_FILE), None)
            state = fetch(att['url']) if att else None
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
    if not state['flags'].get('manage_msgs'):   # let the bot delete pasted logins (skipped quietly if not allowed)
        have = bot_permissions(api, ch.get('guild_id') or '', bot_id) if ch.get('guild_id') else None
        try:
            if have is not None and not have & MANAGE_MSG: raise RuntimeError('bot lacks Manage Messages')
            api('PUT', '/channels/%s/permissions/%s' % (ch['id'], bot_id),
                {'type': 1, 'allow': str((ME_PERMS | MANAGE_MSG) & (have if have is not None else -1)), 'deny': '0'})
            state['flags']['manage_msgs'] = True
        except RuntimeError:
            state['flags']['manage_msgs'] = 'no'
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
        '• **Bills & dates**: "electric bill is due the 15th every month", "paid the electric", "Mom\'s birthday is March 3"\n'
        '• **Packages**: "track 1Z999AA10123456784, it\'s the new controller"\n'
        '• **Notes**: "remember my truck takes 5W-30"\n'
        '• **Emails**: "ask Complete Eye Care for an eye exam next week". I draft it, you reply ✅ and only then I send it\n\n'
        'I post your briefing every morning at 7 and a week-ahead every Sunday at 6 PM, and I nudge you before events, '
        'games, bills, freezes and weather alerts in %s.\n'
        '_This message is my memory: please don\'t delete it._' % TOWN['name'])}


# --- dates, reminders, packages ------------------------------------------------------------------------------------------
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
        return c.replace(day=min(d.day, calendar.monthrange(c.year, c.month)[1]))
    if rep == 'yearly':
        for y in (today.year, today.year + 1):
            c = d.replace(year=y, day=min(d.day, calendar.monthrange(y, d.month)[1]))
            if c >= today: return c
    return None


def prev_date(entry, today):
    """Most recent day (before `today`) this repeating entry happened, or None."""
    try: d = dt.date.fromisoformat(entry['date'])
    except (KeyError, ValueError): return None
    rep = entry.get('repeat') or 'none'
    if rep == 'none': return d if d < today else None
    nxt = next_date(entry, today)
    if not nxt: return None
    p = add_months(nxt, -1 if rep == 'monthly' else -12)
    p = p.replace(day=min(d.day, calendar.monthrange(p.year, p.month)[1]))
    return p if d <= p < today else None


def is_paid(entry, due):
    return bool(due) and entry.get('paid_for') == due.isoformat()


def bill_due_for_payment(entry, today):
    """The occurrence a payment made today most likely covers: an unpaid one in the last 10 days, else the next one."""
    p = prev_date(entry, today)
    if p and (today - p).days <= 10 and not is_paid(entry, p): return p
    return next_date(entry, today)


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
    return parse_local(iso).strftime('%a %b %d, %I:%M %p').replace(' 0', ' ')


def day_text(d, today):
    gap = (d - today).days
    return {0: 'today', 1: 'tomorrow', -1: 'yesterday'}.get(gap, d.strftime('%a %b %d').replace(' 0', ' '))


def track_link(number, carrier=''):
    n = re.sub(r'\s', '', number or '').upper(); c = (carrier or '').lower()
    if not n: return ''
    if n.startswith('1Z') or 'ups' in c: return 'https://www.ups.com/track?tracknum=' + n
    if n.startswith('TBA') or 'amazon' in c: return 'https://www.amazon.com/progress-tracker/package/'
    if 'fedex' in c or (n.isdigit() and len(n) in (12, 15)): return 'https://www.fedex.com/fedextrack/?trknbr=' + n
    if 'usps' in c or (n.isdigit() and len(n) in (20, 22, 26)) or re.fullmatch(r'[A-Z]{2}\d{9}US', n):
        return 'https://tools.usps.com/go/TrackConfirmAction?tLabels=' + n
    return 'https://parcelsapp.com/en/tracking/' + n


def summary(state, today):
    """Plain text of everything the assistant is keeping, for the AI and for 'list'."""
    lines = ['TO-DOS:'] + ['  #%d %s' % (t['id'], t['text']) for t in state['todos']]
    if not state['todos']: lines.append('  (none)')
    lines.append('REMINDERS:')
    for r in sorted(state['reminders'], key=lambda r: r.get('due', '')):
        lines.append('  #%d %s: %s%s' % (r['id'], when_text(r['due']), r['text'], ' (repeats %s)' % r['repeat'] if r.get('repeat') else ''))
    if not state['reminders']: lines.append('  (none)')
    lines.append('BILLS & DATES:')
    for e in state['dates']:
        n = next_date(e, today)
        paid = ' PAID' if e.get('kind') == 'bill' and e.get('paid_for') else ''
        lines.append('  #%d %s %s: next %s%s%s%s%s' % (
            e['id'], e.get('kind', 'date'), e['name'], n.isoformat() if n else 'past',
            ' (%s)' % e['repeat'] if e.get('repeat') not in (None, 'none') else '', ' $%s' % e['amount'] if e.get('amount') else '',
            ' (last paid occurrence %s)' % e['paid_for'] if paid else '', ' autopay' if e.get('autopay') else ''))
    if not state['dates']: lines.append('  (none)')
    lines.append('PACKAGES:')
    lines += ['  #%d %s %s: %s' % (p['id'], p['name'], p.get('number', ''), p.get('status', '?')) for p in state['packages']] or ['  (none)']
    lines.append('NOTES:')
    lines += ['  #%d %s' % (n['id'], n['text']) for n in state['notes']] or ['  (none)']
    return '\n'.join(lines)


# --- tools the AI can use ----------------------------------------------------------------------------------------------
IDS = {'type': 'object', 'properties': {'ids': {'type': 'array', 'items': {'type': 'integer'}}}, 'required': ['ids']}
TOOLS = [
    {'name': 'add_todo', 'description': 'Add an item to the to-do list.',
     'input_schema': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'complete_todo', 'description': 'Remove finished to-do items by id.', 'input_schema': IDS},
    {'name': 'add_reminder', 'description': 'Schedule a reminder message that pings the user at a time (Central time).',
     'input_schema': {'type': 'object', 'properties': {
         'text': {'type': 'string', 'description': 'what to remind them of, written to them'},
         'due': {'type': 'string', 'description': 'local Central time, YYYY-MM-DDTHH:MM'},
         'repeat': {'type': 'string', 'enum': ['none', 'daily', 'weekdays', 'weekly', 'monthly', 'yearly']}},
         'required': ['text', 'due']}},
    {'name': 'cancel_reminder', 'description': 'Delete reminders by id.', 'input_schema': IDS},
    {'name': 'add_date', 'description': 'Track a bill, birthday, anniversary, renewal, appointment or other date. Shown in '
                                        'briefings; bills get a heads-up the evening before and an unpaid warning after.',
     'input_schema': {'type': 'object', 'properties': {
         'kind': {'type': 'string', 'enum': ['bill', 'birthday', 'anniversary', 'renewal', 'appointment', 'other']},
         'name': {'type': 'string'}, 'date': {'type': 'string', 'description': 'YYYY-MM-DD of the next (or a past) occurrence'},
         'repeat': {'type': 'string', 'enum': ['none', 'monthly', 'yearly']},
         'amount': {'type': 'string', 'description': 'optional amount for bills, e.g. 120.50'},
         'pay_link': {'type': 'string', 'description': 'optional https link to the biller\'s pay page'},
         'autopay': {'type': 'boolean', 'description': 'true if the bill is on autopay'}},
         'required': ['kind', 'name', 'date', 'repeat']}},
    {'name': 'update_date', 'description': 'Change a tracked bill/date (new date, amount, pay link, autopay).',
     'input_schema': {'type': 'object', 'properties': {
         'id': {'type': 'integer'}, 'date': {'type': 'string'}, 'amount': {'type': 'string'}, 'pay_link': {'type': 'string'},
         'autopay': {'type': 'boolean'}, 'name': {'type': 'string'}}, 'required': ['id']}},
    {'name': 'mark_paid', 'description': 'Mark bills as paid (by the user, or a payment-received email).', 'input_schema': IDS},
    {'name': 'remove_date', 'description': 'Stop tracking bills/dates by id.', 'input_schema': IDS},
    {'name': 'track_package', 'description': 'Start tracking a package (tracking number optional).',
     'input_schema': {'type': 'object', 'properties': {
         'name': {'type': 'string', 'description': 'what it is, e.g. "Xbox controller (Amazon)"'},
         'number': {'type': 'string'}, 'carrier': {'type': 'string'}, 'status': {'type': 'string'},
         'eta': {'type': 'string', 'description': 'expected delivery YYYY-MM-DD if known'}}, 'required': ['name']}},
    {'name': 'update_package', 'description': 'Record a new status for a tracked package.',
     'input_schema': {'type': 'object', 'properties': {
         'id': {'type': 'integer'}, 'status': {'type': 'string'}, 'eta': {'type': 'string'},
         'delivered': {'type': 'boolean'}}, 'required': ['id', 'status']}},
    {'name': 'remove_package', 'description': 'Stop tracking packages by id.', 'input_schema': IDS},
    {'name': 'draft_email', 'description': (
        'Prepare an email from the user\'s Gmail (e.g. an appointment request to an office). It is NOT sent: it is shown '
        'to the user, who must approve it with ✅. Never say an email was sent. Find the recipient\'s real address with web '
        'search first (official site); if you cannot find one, give the phone number instead of guessing. Write it as the '
        'user, short and polite, signed with their name and phone number; ask them for those first if you don\'t know them.'),
     'input_schema': {'type': 'object', 'properties': {
         'to': {'type': 'string'}, 'subject': {'type': 'string'}, 'body': {'type': 'string'},
         'replaces': {'type': 'integer', 'description': 'id of an earlier draft this revision replaces'}},
         'required': ['to', 'subject', 'body']}},
    {'name': 'save_note', 'description': 'Remember a fact about the user\'s life for later (sizes, preferences, numbers they give).',
     'input_schema': {'type': 'object', 'properties': {'text': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'remove_note', 'description': 'Forget notes by id.', 'input_schema': IDS},
]
WEB_SEARCH = {'type': 'web_search_20250305', 'name': 'web_search', 'max_uses': 3}


def _find(items, i):
    return next((x for x in items if x['id'] == i), None)


def run_tool(state, name, args, today=None):
    today = today or dt.datetime.now(CT).date()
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
        same = next((e for e in state['dates'] if e['name'].lower() == args['name'].lower()[:120]), None)
        if same:   # an email about a bill already tracked: update it instead of adding a duplicate
            return run_tool(state, 'update_date', dict(args, id=same['id']), today)
        i = new_id(state)
        state['dates'].append({'id': i, 'kind': args.get('kind', 'other'), 'name': args['name'][:120], 'date': args['date'],
                               'repeat': args.get('repeat') or 'none', 'amount': (args.get('amount') or '')[:20],
                               'pay_link': (args.get('pay_link') or '')[:400] if (args.get('pay_link') or '').startswith('https://') else '',
                               'autopay': bool(args.get('autopay'))})
        return 'tracking #%d' % i
    if name == 'update_date':
        e = _find(state['dates'], args.get('id'))
        if not e: return 'no such id'
        if args.get('date'):
            try: dt.date.fromisoformat(args['date']); e['date'] = args['date']
            except ValueError: return 'error: date must be YYYY-MM-DD'
        for k in ('amount', 'name'):
            if args.get(k): e[k] = str(args[k])[:120]
        if (args.get('pay_link') or '').startswith('https://'): e['pay_link'] = args['pay_link'][:400]
        if 'autopay' in args: e['autopay'] = bool(args['autopay'])
        return 'updated #%d' % e['id']
    if name == 'mark_paid':
        done = []
        for e in state['dates']:
            if e['id'] in ids:
                due = bill_due_for_payment(e, today)
                if due: e['paid_for'] = due.isoformat(); done.append('#%d for %s' % (e['id'], due.isoformat()))
        return 'marked paid: ' + (', '.join(done) or 'none')
    if name == 'remove_date':
        n = len(state['dates']); state['dates'] = [e for e in state['dates'] if e['id'] not in ids]
        return 'removed %d' % (n - len(state['dates']))
    if name == 'track_package':
        number = re.sub(r'\s', '', args.get('number') or '')[:40]
        same = next((p for p in state['packages'] if number and p.get('number') == number), None)
        if same: return run_tool(state, 'update_package', {'id': same['id'], 'status': args.get('status') or same['status'],
                                                           'eta': args.get('eta')}, today)
        i = new_id(state)
        state['packages'].append({'id': i, 'name': args['name'][:120], 'number': number, 'carrier': (args.get('carrier') or '')[:30],
                                  'status': (args.get('status') or 'Waiting for updates')[:200], 'eta': (args.get('eta') or '')[:10],
                                  'link': track_link(number, args.get('carrier')), 'since': today.isoformat()})
        return 'tracking package #%d' % i
    if name == 'update_package':
        p = _find(state['packages'], args.get('id'))
        if not p: return 'no such id'
        p['status'] = (args.get('status') or p['status'])[:200]
        if args.get('eta'): p['eta'] = args['eta'][:10]
        if args.get('delivered'): p['delivered'] = today.isoformat()
        return 'updated package #%d' % p['id']
    if name == 'remove_package':
        n = len(state['packages']); state['packages'] = [p for p in state['packages'] if p['id'] not in ids]
        return 'removed %d' % (n - len(state['packages']))
    if name == 'draft_email':
        to = (args.get('to') or '').strip()
        if not EMAIL_RE.match(to): return 'error: "%s" is not an email address' % to[:80]
        if args.get('replaces'):
            state['drafts'] = [d for d in state['drafts'] if d['id'] != args['replaces']]
        i = new_id(state)
        state['drafts'].append({'id': i, 'to': to, 'subject': (args.get('subject') or '')[:200], 'body': (args.get('body') or '')[:4000],
                                'created': dt.datetime.now(CT).isoformat(timespec='minutes'), 'msg': ''})
        return 'draft #%d saved and will be shown to the user for approval. It is NOT sent until they reply ✅.' % i
    if name == 'save_note':
        i = new_id(state); state['notes'].append({'id': i, 'text': args['text'][:500]}); return 'saved note #%d' % i
    if name == 'remove_note':
        n = len(state['notes']); state['notes'] = [x for x in state['notes'] if x['id'] not in ids]
        return 'removed %d' % (n - len(state['notes']))
    return 'unknown tool'


def calendar_events(ctx, start, end, now):
    if not ctx or not ctx.ics: return None
    text = ctx.cached('calendar', 600, lambda: ctx.fetch_text(ctx.ics), now)
    if not text: return None
    try: return assistant_cal.events_between(text, start, end, CT)
    except Exception as e:
        log('calendar unreadable:', type(e).__name__); return None


def event_line(e, today=None):
    when = 'all day' if e['all_day'] else e['start'].strftime('%I:%M %p').lstrip('0')
    day = (day_text(e['start'].date(), today) + ' ') if today else ''
    return '%s%s · %s%s' % (day, when, e['title'], ' (%s)' % e['location'][:60] if e.get('location') else '')


def system_prompt(state, now, ctx=None):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    evs = calendar_events(ctx, start, start + dt.timedelta(days=8), now)
    cal = ('\n'.join('  ' + event_line(e, now.date()) for e in evs) or '  (nothing)') if evs is not None else '  (calendar not connected)'
    return (
        'You are the user\'s personal assistant for their personal life, chatting in a private Discord channel only they '
        'can see. They live in %s (Central time) and are German. It is now %s. Their teams: OKC Thunder, Oklahoma Sooners '
        '(football, softball), Pittsburgh Steelers, Bayern Munich. Be warm, direct and brief like a great human assistant '
        'texting back: lead with the answer, short paragraphs or a short list, Discord markdown, no filler. Use the tools to '
        'keep their to-dos, reminders, bills/dates, packages and notes; when they mention something to remember or a time, '
        'act on it and confirm in one line (resolve "Tuesday", "tomorrow", "in 2 hours" to an exact local time; default '
        '9:00 AM if only a day is given). When they say they paid a bill, use mark_paid. You cannot pay bills, buy things '
        'for them; if asked, say so and offer reminders, pay links or autopay advice instead. You can draft emails with '
        'draft_email (the user approves each one with ✅ before it goes out; say "here\'s the draft" never "sent"). Use web '
        'search for anything current (prices, news, hours, scores, weather beyond today). For money, legal or health '
        'questions give useful facts and say when a professional should weigh in. Watch for calendar clashes and mention them.\n\n'
        'Long-term memory of earlier conversations:\n%s\n\nTheir calendar (next 8 days):\n%s\n\n'
        'What you are keeping for them right now:\n%s' % (
            TOWN['name'], now.strftime('%A %B %d %Y, %I:%M %p'), state.get('long_memory') or '  (nothing yet)', cal,
            summary(state, now.date())))


def ask_claude(key, model, system, messages, opener=urllib.request.urlopen, tools=None, max_tokens=1500):
    body = {'model': model, 'max_tokens': max_tokens, 'system': system, 'messages': messages}
    if tools: body['tools'] = tools
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', method='POST', data=json.dumps(body).encode(),
                                 headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    with opener(req, timeout=120) as r:
        return json.loads(r.read().decode())


def tool_loop(state, ctx, system, msgs, tools, today):
    """Ask Claude, run its tool calls, repeat. Returns (reply text, error text or None)."""
    text = ''
    for _ in range(8):
        try:
            res = ctx.ask(ctx.key, ctx.model, system, msgs, tools=tools)
        except urllib.error.HTTPError as e:
            if e.code == 400 and WEB_SEARCH in tools:          # web search not available on this key/model: go without
                tools = [t for t in tools if t is not WEB_SEARCH]; continue
            if e.code in (401, 403): return '', '🔑 My AI key was refused. Paste a fresh Claude API key here and I\'ll save it.'
            if e.code == 400: return '', '⚠️ The AI couldn\'t read that one (error 400). Try saying it another way.'
            return '', '⚠️ My AI brain is busy right now (error %d). Try again in a minute.' % e.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return '', '⚠️ Couldn\'t reach my AI brain just now. Try again in a minute.'
        content = res.get('content') or []
        text = '\n'.join(b.get('text', '') for b in content if b.get('type') == 'text').strip()
        uses = [b for b in content if b.get('type') == 'tool_use']
        if res.get('stop_reason') != 'tool_use' or not uses:
            break
        msgs.append({'role': 'assistant', 'content': content})
        msgs.append({'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': b['id'],
                                                  'content': run_tool(state, b['name'], b.get('input') or {}, today)} for b in uses]})
    return text, None


def converse(state, ctx, user_content, now):
    """One chat exchange. Returns the reply text; updates lists, history and long-term memory."""
    msgs = [dict(m) for m in state['history']] + [{'role': 'user', 'content': user_content}]
    text, err = tool_loop(state, ctx, system_prompt(state, now, ctx), msgs, TOOLS + [WEB_SEARCH], now.date())
    if err: return err
    text = text or '👍'
    plain_user = user_content if isinstance(user_content, str) else ' '.join(
        b.get('text', '[image]') if b.get('type') == 'text' else '[image]' for b in user_content)
    state['history'] += [{'role': 'user', 'content': plain_user[:2000]}, {'role': 'assistant', 'content': text[:2000]}]
    if len(state['history']) > HISTORY:
        fold_memory(state, ctx)
    return text


def fold_memory(state, ctx):
    """Fold older chat into a short long-term memory so nothing important is forgotten."""
    old, recent = state['history'][:-KEEP_RECENT], state['history'][-KEEP_RECENT:]
    convo = '\n'.join('%s: %s' % (m['role'], m['content'] if isinstance(m['content'], str) else '') for m in old)
    try:
        res = ctx.ask(ctx.key, ctx.model, (
            'You maintain a personal assistant\'s long-term memory of the user. Merge the existing memory with anything '
            'durable from the conversation below: facts about their life, people, preferences, plans, decisions, ongoing '
            'situations. Drop small talk and one-off answers. Do NOT repeat to-dos, reminders, bills or notes (kept '
            'elsewhere). Bullet points, at most 2500 characters. Output only the memory.'),
            [{'role': 'user', 'content': 'EXISTING MEMORY:\n%s\n\nCONVERSATION:\n%s' % (state.get('long_memory') or '(none)', convo)}],
            max_tokens=1200)
        mem = '\n'.join(b.get('text', '') for b in res.get('content') or [] if b.get('type') == 'text').strip()
        if mem: state['long_memory'] = mem[:3000]
    except Exception as e:
        log('memory fold skipped:', type(e).__name__)
    state['history'] = recent if recent[0]['role'] == 'user' else recent[1:]


def plain_commands(state, text, today):
    """No AI key: understand a few plain commands so the lists still work."""
    t = text.strip(); low = t.lower()
    m = re.match(r'(?:todo|add)\s+(.+)', t, re.I)
    if m: return '✅ ' + run_tool(state, 'add_todo', {'text': m.group(1)}, today)
    m = re.match(r'done\s+([\d ,]+)$', low)
    if m: return '✅ ' + run_tool(state, 'complete_todo', {'ids': [int(x) for x in re.findall(r'\d+', m.group(1))]}, today)
    if low in ('list', 'todo', 'todos', 'show', 'status'): return '```\n%s\n```' % summary(state, today)
    return None


# --- pasted logins -> encrypted GitHub secrets -------------------------------------------------------------------------
ICS_RE = re.compile(r'https://calendar\.google\.com/calendar/ical/\S+?\.ics')
KEY_RE = re.compile(r'\bsk-ant-[A-Za-z0-9_\-]{20,}')
# only a short message that is just "address + 16-letter app password" (so normal chat mentioning an email is never eaten)
GMAIL_RE = re.compile(r'^\W*(?:gmail\W+)?([A-Za-z0-9._%+\-]+@(?:gmail|googlemail)\.com)[\s,:;/|-]+'
                      r'(?:(?:app\s*)?password\W+)?([a-z]{4} ?[a-z]{4} ?[a-z]{4} ?[a-z]{4})\W*$', re.I)


def pasted_secrets(text):
    """[(secret name, value, label)] found in a message."""
    out = []
    m = ICS_RE.search(text or '')
    if m: out.append(('GOOGLE_CALENDAR_ICS', m.group(0), 'Google Calendar link'))
    m = KEY_RE.search(text or '')
    if m: out.append(('ANTHROPIC_API_KEY', m.group(0), 'Claude API key'))
    m = GMAIL_RE.search(text or '')
    if m:
        out.append(('GMAIL_ADDRESS', m.group(1), 'Gmail address'))
        out.append(('GMAIL_APP_PASSWORD', m.group(2).replace(' ', '').lower(), 'Gmail app password'))
    return out


def handle_secrets(api, ch, msg, found, ctx):
    try: api('DELETE', '/channels/%s/messages/%s' % (ch['id'], msg['id'])); deleted = True
    except RuntimeError: deleted = False
    saved, failed = [], []
    for name, value, label in found:
        why = ctx.save_secret(ctx.gh_token, name, value) if ctx.gh_token else 'no GitHub token with secret access'
        (saved if why is None else failed).append((label, name, why))
    lines = []
    if saved: lines.append('🔐 Saved securely: %s. I\'ll start using %s within 15 minutes.' % (
        ', '.join(l for l, _, _ in saved), 'it' if len(saved) == 1 else 'them'))
    if failed:
        lines.append('⚠️ I couldn\'t save %s myself (%s). Add %s by hand: GitHub → **prediction-contest** → Settings → '
                     'Secrets and variables → Actions → New repository secret.' % (
                         ', '.join(l for l, _, _ in failed), failed[0][2], ', '.join('`%s`' % n for _, n, _ in failed)))
    lines.append('🗑️ I deleted your message so it isn\'t sitting in the chat.' if deleted else
                 '🗑️ Please delete your message with the login now (I\'m not allowed to).')
    api('POST', '/channels/%s/messages' % ch['id'], {'content': '\n'.join(lines), 'allowed_mentions': {'parse': []}})


def setup_text(ctx):
    steps = []
    if not ctx.key:
        steps.append('**🧠 AI brain**: go to console.anthropic.com → API Keys → Create Key, and paste the key here.')
    if not ctx.ics:
        steps.append('**📅 Google Calendar**: on a computer open calendar.google.com → ⚙️ Settings → click your calendar '
                     'under "Settings for my calendars" → scroll to **Secret address in iCal format** → copy it and paste it here.')
    if not all(ctx.gmail):
        steps.append('**📧 Gmail** (I never delete or mark anything, and only send emails you approve with ✅): open myaccount.google.com/apppasswords '
                     '(needs 2-Step Verification on) → name it "assistant" → Create. Paste here your Gmail address and the '
                     '16-letter password in one message, like `me@gmail.com abcd efgh ijkl mnop`.')
    if not steps: return None
    return ('⚙️ **Finish setting me up**: paste these here and I\'ll save them as encrypted secrets and delete your message.\n\n'
            + '\n\n'.join('%d. %s' % (i + 1, s) for i, s in enumerate(steps)))


# --- weather, games, briefings -----------------------------------------------------------------------------------------
def forecast(ctx, now):
    u = ('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&current=temperature_2m,weather_code'
         '&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max'
         '&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=America%%2FChicago&forecast_days=8') % (TOWN['lat'], TOWN['lon'])
    return ctx.cached('forecast', 3600, lambda: ctx.fetch(u), now)


def weather_line(f, i=0):
    try:
        d = f['daily']
        line = '%s · high **%d°**, low %d° · rain %d%% · wind up to %d mph' % (
            WMO.get(d['weather_code'][i], '🌡️'), round(d['temperature_2m_max'][i]), round(d['temperature_2m_min'][i]),
            d['precipitation_probability_max'][i] or 0, round(d['wind_speed_10m_max'][i]))
        return line + (' (now %d°)' % round(f['current']['temperature_2m']) if i == 0 else '')
    except (TypeError, KeyError, IndexError, ValueError):
        return 'Weather unavailable right now.'


def team_games(day, ctx, now):
    def load():
        out, seen = [], set()
        for icon, label, names, path, extra in TEAMS:
            try:
                board = ctx.fetch('https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard?dates=%s%s' % (path, day.strftime('%Y%m%d'), extra))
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
                if start.date() != day: continue
                tv = ', '.join(n for b in comp.get('broadcasts') or [] for n in b.get('names') or [])[:40]
                out.append({'id': ev.get('id'), 'start': start.isoformat(), 'text': '%s %s %s %s' % (
                    icon, label, 'vs' if mine[0].get('homeAway') == 'home' else '@', (opp.get('team') or {}).get('shortDisplayName', '?')),
                    'tv': tv})
        return sorted(out, key=lambda g: g['start'])
    return ctx.cached('games-' + day.isoformat(), 3600, load, now) or []


def game_line(g):
    return '%s · %s%s' % (g['text'], dt.datetime.fromisoformat(g['start']).strftime('%I:%M %p').lstrip('0'),
                          ' · 📺 ' + g['tv'] if g['tv'] else '')


def bill_line(e, due, today):
    icon = KIND_ICON.get(e.get('kind'), '📌')
    tail = ''
    if e.get('kind') == 'bill':
        tail = ' ✅ paid' if is_paid(e, due) else ' · autopay' if e.get('autopay') else ''
        if not is_paid(e, due) and e.get('pay_link'): tail += ' · [pay](%s)' % e['pay_link']
    return '%s **%s**%s · %s%s' % (icon, e['name'], ' ($%s)' % e['amount'] if e.get('amount') else '', day_text(due, today), tail)


def upcoming_dates(state, today, days):
    out = []
    for e in state['dates']:
        n = next_date(e, today)
        if n and (n - today).days <= days: out.append((n, bill_line(e, n, today)))
    return [t for _, t in sorted(out)]


def package_lines(state):
    return ['📦 **%s** · %s%s%s' % (p['name'], p.get('status', '?'), ' · ETA %s' % p['eta'] if p.get('eta') else '',
                                    ' · [track](%s)' % p['link'] if p.get('link') else '')
            for p in state['packages'] if not p.get('delivered')]


def field(name, lines, empty):
    text = '\n'.join(lines)
    if len(text) > 1000: text = text[:990].rsplit('\n', 1)[0] + '\n…'
    return {'name': name, 'value': text or empty, 'inline': False}


def briefing(state, now, ctx):
    today = now.date()
    fields = [field('🌤️ Weather in ' + TOWN['name'], [weather_line(forecast(ctx, now))], '-')]
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    evs = calendar_events(ctx, start, start + dt.timedelta(days=1), now)
    if evs is not None:
        lines = [event_line(e) for e in evs]
        lines += ['⚠️ Clash: **%s** and **%s** overlap' % (a['title'], b['title']) for a, b in assistant_cal.clashes(evs)]
        fields.append(field('📅 Calendar', lines, 'Nothing on your calendar.'))
    rem = [r for r in sorted(state['reminders'], key=lambda r: r['due']) if parse_local(r['due']).date() == today]
    fields.append(field('⏰ Reminders today', ['%s · %s' % (parse_local(r['due']).strftime('%I:%M %p').lstrip('0'), r['text']) for r in rem],
                        'None.'))
    fields.append(field('💵 Bills & dates (next 7 days)', upcoming_dates(state, today, 7), 'Nothing due.'))
    todos = state['todos']
    fields.append(field('✅ To-do (%d)' % len(todos), ['• ' + t['text'] for t in todos[:10]] +
                        (['…and %d more' % (len(todos) - 10)] if len(todos) > 10 else []), 'All clear.'))
    pk = package_lines(state)
    if pk: fields.append(field('📦 Packages', pk, '-'))
    games = team_games(today, ctx, now)
    if games: fields.append(field('🏟️ Your teams today', [game_line(g) for g in games], '-'))
    return {'title': '☀️ Good morning · %s' % now.strftime('%A, %B %d').replace(' 0', ' '), 'color': COLOR, 'fields': fields}


def week_ahead(state, now, ctx):
    today = now.date()
    fields = []
    f = forecast(ctx, now)
    if f:
        lines = []
        for i in range(1, 8):
            try: d = dt.date.fromisoformat(f['daily']['time'][i])
            except (KeyError, IndexError, TypeError, ValueError): break
            lines.append('%s · %s' % (d.strftime('%a'), weather_line(f, i).split(' · rain')[0]))
        fields.append(field('🌤️ Weather', lines, '-'))
    start = (now + dt.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    evs = calendar_events(ctx, start, start + dt.timedelta(days=7), now)
    if evs is not None:
        fields.append(field('📅 Calendar', [event_line(e, today) for e in evs] +
                            ['⚠️ Clash: **%s** and **%s**' % (a['title'], b['title']) for a, b in assistant_cal.clashes(evs)],
                            'Nothing on your calendar.'))
    rem = [r for r in sorted(state['reminders'], key=lambda r: r['due']) if 0 < (parse_local(r['due']).date() - today).days <= 7]
    fields.append(field('⏰ Reminders', ['%s · %s' % (when_text(r['due']), r['text']) for r in rem], 'None.'))
    fields.append(field('💵 Bills & dates', [t for t in upcoming_dates(state, today, 8) if 'today' not in t], 'Nothing due.'))
    games = []
    for i in range(1, 8):
        day = today + dt.timedelta(days=i)
        games += ['%s · %s' % (day.strftime('%a'), game_line(g)) for g in team_games(day, ctx, now)]
    if games: fields.append(field('🏟️ Your teams', games, '-'))
    pk = package_lines(state)
    if pk: fields.append(field('📦 Packages', pk, '-'))
    if state['todos']: fields.append(field('✅ Still on your list (%d)' % len(state['todos']), ['• ' + t['text'] for t in state['todos'][:8]], '-'))
    return {'title': '🗓️ Your week ahead · %s – %s' % ((today + dt.timedelta(days=1)).strftime('%b %d'),
                                                       (today + dt.timedelta(days=7)).strftime('%b %d')), 'color': 0x3498DB, 'fields': fields}


# --- nudges ------------------------------------------------------------------------------------------------------------
def once(state, key, now):
    """True the first time `key` is seen (keys are kept ~10 days)."""
    if key in state['sent']: return False
    state['sent'][key] = now.date().isoformat()
    cutoff = (now.date() - dt.timedelta(days=10)).isoformat()
    state['sent'] = {k: v for k, v in state['sent'].items() if v >= cutoff}
    return True


def nws_alerts(ctx, now):
    return ctx.cached('nws', 120, lambda: ctx.fetch('https://api.weather.gov/alerts/active?point=%s,%s' % (TOWN['lat'], TOWN['lon']),
                                                    headers={'Accept': 'application/geo+json'}), now)


def nudges(state, now, ctx):
    """[(text, ping)] that should go out now."""
    out, today = [], now.date()
    soon = now + dt.timedelta(minutes=30)
    # calendar events 30 min ahead
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for e in calendar_events(ctx, start, start + dt.timedelta(days=1), now) or []:
        if not e['all_day'] and now < e['start'] <= soon and once(state, 'ev:%s:%s' % (e['title'][:40], e['start'].isoformat()), now):
            out.append(('📅 In %d min: **%s**%s' % (max(1, round((e['start'] - now).total_seconds() / 60)), e['title'],
                                                    ' at %s' % e['location'][:80] if e.get('location') else ''), True))
    # your teams 30 min before
    for g in team_games(today, ctx, now):
        s = dt.datetime.fromisoformat(g['start'])
        if now < s <= soon and once(state, 'game:%s' % g['id'], now):
            out.append(('🏟️ %s starts at %s%s' % (g['text'], s.strftime('%I:%M %p').lstrip('0'), ' on ' + g['tv'] if g['tv'] else ''), False))
    # freeze warning
    f = forecast(ctx, now)
    if f and now.hour >= FREEZE_HOUR:
        try: low = f['daily']['temperature_2m_min'][1]          # tomorrow's low = tonight / early morning
        except (KeyError, IndexError, TypeError): low = None
        if low is not None and low <= FREEZE_F and once(state, 'freeze:' + today.isoformat(), now):
            out.append(('🥶 Hard freeze tonight: down to **%d°** in %s. Drip the faucets, cover outdoor pipes and plants, '
                        'bring pets in.' % (round(low), TOWN['name']), True))
    # National Weather Service alerts for your town
    data = nws_alerts(ctx, now)
    for a in ((data or {}).get('features') or [])[:5]:
        p = a.get('properties') or {}
        if p.get('status', 'Actual') != 'Actual' or p.get('messageType') == 'Cancel': continue
        if once(state, 'nws:%s' % (p.get('id') or a.get('id')), now):
            sev = p.get('severity') in ('Extreme', 'Severe')
            out.append(('%s **%s**: %s' % ('🚨' if sev else '⚠️', p.get('event', 'Weather alert'),
                                           (p.get('headline') or '')[:400]), sev))
    # bills: heads-up the evening before, warning the morning after if not paid
    for e in state['dates']:
        if e.get('kind') != 'bill': continue
        nxt = next_date(e, today)
        if now.hour >= BILL_NUDGE_HOUR and nxt == today + dt.timedelta(days=1) and not is_paid(e, nxt) \
                and once(state, 'bill:%d:%s' % (e['id'], nxt.isoformat()), now):
            out.append(('💵 **%s**%s is due tomorrow%s.%s' % (
                e['name'], ' ($%s)' % e['amount'] if e.get('amount') else '',
                ' (autopay should cover it)' if e.get('autopay') else '',
                ' Pay here: %s' % e['pay_link'] if e.get('pay_link') and not e.get('autopay') else ''), True))
        prev = prev_date(e, today)
        if prev and prev == today - dt.timedelta(days=1) and now.hour >= 9 and not is_paid(e, prev) \
                and once(state, 'unpaid:%d:%s' % (e['id'], prev.isoformat()), now):
            out.append(('❗ **%s** was due yesterday and I haven\'t seen a payment confirmation. %s Tell me "paid %s" '
                        'if it\'s done.' % (e['name'], 'Pay here: %s.' % e['pay_link'] if e.get('pay_link') else '', e['name']), True))
    # delivered packages drop off the list after 3 days
    state['packages'] = [p for p in state['packages'] if not p.get('delivered') or
                         (today - dt.date.fromisoformat(p['delivered'])).days < 3]
    return out


# --- email ---------------------------------------------------------------------------------------------------------------
MAIL_TOOLS = [t for t in TOOLS if t['name'] in ('add_date', 'update_date', 'mark_paid', 'track_package', 'update_package', 'add_reminder')]


def check_mail(state, now, ctx):
    """Read new bill/shipping/appointment mail and act on it. Returns a short note for the user, or None."""
    if not (ctx.key and all(ctx.gmail)): return None
    try:
        recent = {x['to'] for x in state['sent_mail']}
        last, mails = ctx.mail(ctx.gmail[0], ctx.gmail[1], state['mail_uid'], always_from=recent)
    except Exception as e:
        log('mail check failed:', type(e).__name__)
        if once(state, 'mailfail:' + now.date().isoformat(), now):
            return '📧 I couldn\'t log in to Gmail (%s). If you changed your password, make a new app password and paste it here.' % type(e).__name__
        return None
    state['mail_uid'] = last
    log('mail: %d new to look at' % len(mails))
    if not mails: return None
    body = '\n\n'.join('EMAIL %d\nFrom: %s\nDate: %s\nSubject: %s\nLinks: %s\n%s' % (
        i + 1, m['from'], m['date'], m['subject'], ' | '.join(m['links']) or '-', m['text'][:2500]) for i, m in enumerate(mails))
    system = (
        'You read new emails for the user\'s personal assistant. Today is %s (Central). Act ONLY on: bills/statements with '
        'an amount or due date (add_date kind bill, or update_date if already tracked; include the pay link from Links if '
        'one is there; autopay true if the email says it will be paid automatically), payment confirmations '
        '(mark_paid on the matching bill), orders/shipping/delivery updates (track_package or update_package; '
        'delivered=true when delivered), and appointments/reservations (add_date kind appointment, plus add_reminder a day '
        'before at 6 PM). Emails from someone the user recently emailed (%s) are replies: always report them in a line '
        'starting with 📨 that says who replied and what they need or offer (e.g. times offered, what to bring), and if an '
        'appointment is confirmed add it as above. Ignore marketing, newsletters and anything else. Never invent amounts '
        'or dates. Then write one short line per thing you did or reply you saw, starting with an emoji (💵 📦 ✅ 📅 📨). '
        'If there is nothing, reply exactly NONE.\n\n'
        'What is tracked now:\n%s' % (now.strftime('%A %B %d %Y'), ', '.join(sorted({x['to'] for x in state['sent_mail']})) or 'nobody',
                                     summary(state, now.date())))
    text, err = tool_loop(state, ctx, system, [{'role': 'user', 'content': body}], MAIL_TOOLS, now.date())
    if err or not text or text.strip().upper().startswith('NONE'): return None
    return '📧 **From your email:**\n' + text


# --- emails you approve ------------------------------------------------------------------------------------------------
CHECK, CROSS = '✅', '❌'


def draft_embed(d):
    return {'title': '📝 Draft email #%d (not sent yet)' % d['id'], 'color': 0xF1C40F,
            'description': ('**To:** %s\n**Subject:** %s\n\n%s' % (d['to'], d['subject'], d['body']))[:4000],
            'footer': {'text': 'Reply ✅ or tap ✅ to send it from your Gmail · ❌ to cancel · or tell me what to change'}}


def post_drafts(api, ch, state):
    for d in state['drafts']:
        if d.get('msg'): continue
        m = post(api, ch, '', embeds=[draft_embed(d)])
        d['msg'] = m.get('id', '')
        for emoji in (CHECK, CROSS):                  # one-tap approve / cancel (skipped if the bot can't react)
            try: api('PUT', '/channels/%s/messages/%s/reactions/%s/@me' % (ch['id'], d['msg'], urllib.parse.quote(emoji)))
            except RuntimeError: break


def sends_today(state, now):
    return sum(1 for x in state['sent_mail'] if x.get('date', '')[:10] == now.date().isoformat())


def send_draft(api, ch, state, ctx, d, now):
    state['drafts'] = [x for x in state['drafts'] if x['id'] != d['id']]
    if not all(ctx.gmail):
        state['drafts'].append(d)
        post(api, ch, '📧 I can\'t send yet: Gmail isn\'t connected. Paste your Gmail address and app password here first; '
                      'draft #%d is kept.' % d['id']); return
    if sends_today(state, now) >= MAX_SENDS_PER_DAY:
        state['drafts'].append(d)
        post(api, ch, '✋ That would be more than %d emails today, so I\'m holding draft #%d. Approve it again tomorrow.' % (MAX_SENDS_PER_DAY, d['id'])); return
    try:
        ctx.send(ctx.gmail[0], ctx.gmail[1], d['to'], d['subject'], d['body'])
    except Exception as e:
        log('send failed:', type(e).__name__)
        state['drafts'].append(dict(d, msg=d.get('msg', '')))
        post(api, ch, '⚠️ Gmail didn\'t accept draft #%d (%s). Nothing was sent; reply ✅ to try again.' % (d['id'], type(e).__name__)); return
    state['sent_mail'] = [x for x in state['sent_mail'] if x.get('date', '') >= (now.date() - dt.timedelta(days=60)).isoformat()]
    state['sent_mail'].append({'to': d['to'].lower(), 'subject': d['subject'][:120], 'date': now.isoformat(timespec='minutes')})
    log('email sent (1)')
    post(api, ch, '📤 Sent to **%s**: "%s". I\'ll tell you when they reply.' % (d['to'], d['subject']))


def pick_draft(state, num):
    pending = [d for d in state['drafts'] if d.get('msg')]
    if num: return next((d for d in pending if d['id'] == int(num)), None)
    return pending[-1] if pending else None


def approval(api, ch, state, ctx, text, now):
    """Handle '✅' / 'send 3' / '❌' replies to drafts. True when the message was one of those."""
    if not state['drafts']: return False
    for rx, go in ((APPROVE_RE, True), (CANCEL_RE, False)):
        m = rx.match(text or '')
        if not m: continue
        d = pick_draft(state, m.group(1))
        if not d:
            post(api, ch, 'I don\'t have a draft #%s waiting.' % m.group(1)); return True
        if go: send_draft(api, ch, state, ctx, d, now)
        else:
            state['drafts'] = [x for x in state['drafts'] if x['id'] != d['id']]
            post(api, ch, '🗑️ Draft #%d cancelled. Nothing was sent.' % d['id'])
        return True
    return False


def check_reactions(api, ch, owner, state, ctx, now):
    """One-tap approval: you tapping ✅ (send) or ❌ (cancel) on a draft."""
    for d in [x for x in state['drafts'] if x.get('msg')][-3:]:
        for emoji, go in ((CHECK, True), (CROSS, False)):
            try: users = api('GET', '/channels/%s/messages/%s/reactions/%s' % (ch['id'], d['msg'], urllib.parse.quote(emoji))) or []
            except RuntimeError: continue
            if isinstance(users, list) and any(isinstance(u, dict) and u.get('id') == owner for u in users):
                if go: send_draft(api, ch, state, ctx, d, now)
                else:
                    state['drafts'] = [x for x in state['drafts'] if x['id'] != d['id']]
                    post(api, ch, '🗑️ Draft #%d cancelled. Nothing was sent.' % d['id'])
                break


def expire_drafts(state, now):
    keep = []
    for d in state['drafts']:
        try:
            made = dt.datetime.fromisoformat(d['created'])
            made = made if made.tzinfo else made.replace(tzinfo=CT)
            old = (now - made).total_seconds() > DRAFT_HOURS * 3600
        except (KeyError, ValueError): old = True
        if not old: keep.append(d)
    state['drafts'] = keep


# --- main loop ----------------------------------------------------------------------------------------------------------
def image_blocks(msg):
    return [{'type': 'image', 'source': {'type': 'url', 'url': a['url']}} for a in msg.get('attachments') or []
            if (a.get('content_type') or '').startswith('image/')][:3]


def post(api, ch, content, ping_owner=None, **extra):
    body = dict({'content': content, 'allowed_mentions': {'users': [ping_owner]} if ping_owner else {'parse': []}}, **extra)
    if ping_owner: body['content'] = '<@%s> %s' % (ping_owner, content)
    return api('POST', '/channels/%s/messages' % ch['id'], body)


def handle(api, ch, owner, state, msg, ctx, now):
    text = (msg.get('content') or '').strip()
    imgs = image_blocks(msg)
    if not text and not imgs:
        if msg.get('attachments') or msg.get('embeds') or msg.get('sticker_items'): return
        if not state['flags'].get('intent_notice'):
            state['flags']['intent_notice'] = True
            post(api, ch, '👋 I can see you wrote something but Discord hides the text from me. One-time fix (30 seconds):\n'
                          '1. Open https://discord.com/developers/applications → your Odds & Ends bot → **Bot**\n'
                          '2. Turn on **Message Content Intent** → **Save Changes**\n'
                          'Until then, start messages with an @mention of me and I can read them.')
        return
    found = pasted_secrets(text)
    if found:
        handle_secrets(api, ch, msg, found, ctx); return          # never sent to the AI or kept in history
    w = None if imgs else whisk3y_cmd(text)
    if w:                                                         # "do 2" / "skip 2": an answer to Whisk3y's report
        nums = 'everything' if w[1] == 'all' else ', '.join('#%d' % n for n in w[1])
        post(api, ch, ('👍 Got it: Whisk3y will do %s on its next check (within 2 hours) and confirm here.' if w[0] == 'do'
                       else '👌 Got it: Whisk3y will skip %s.') % nums,
             message_reference={'message_id': msg['id'], 'fail_if_not_exists': False})
        return
    if not imgs and approval(api, ch, state, ctx, re.sub(r'<@!?\d+>', '', text), now):
        return                                                    # approving/cancelling a draft is decided here, never by the AI
    text = re.sub(r'<@!?\d+>', '', text).strip()
    if ctx.key:
        try: api('POST', '/channels/%s/typing' % ch['id'])
        except RuntimeError: pass
        content = text if not imgs else imgs + [{'type': 'text', 'text': text or 'What is this?'}]
        reply = converse(state, ctx, content, now)
    else:
        reply = plain_commands(state, text, now.date()) or (
            '🧠 My AI brain isn\'t connected yet, so I only understand `todo <thing>`, `done <number>` and `list`. '
            'Paste your Claude API key here (console.anthropic.com → API Keys) and I\'ll answer anything.')
    for i, part in enumerate(chunks(reply)):
        extra = {'message_reference': {'message_id': msg['id'], 'fail_if_not_exists': False}} if i == 0 else {}
        post(api, ch, part, **extra)
    post_drafts(api, ch, state)


def tick(api, ch, owner, state, now, ctx):
    """One check. Returns True when the state changed."""
    before = json.dumps(state, sort_keys=True)
    for r in due_reminders(state, now):
        post(api, ch, '⏰ ' + r['text'][:1800], ping_owner=owner)
    if now.hour >= BRIEF_HOUR and state['briefing_day'] != now.date().isoformat():
        state['briefing_day'] = now.date().isoformat()
        post(api, ch, '', ping_owner=owner, embeds=[briefing(state, now, ctx)])
        log('Morning briefing posted.')
    if (now.weekday(), now.hour) >= WEEK_AHEAD and now.weekday() == WEEK_AHEAD[0] and state['week_day'] != now.date().isoformat():
        state['week_day'] = now.date().isoformat()
        post(api, ch, '', ping_owner=owner, embeds=[week_ahead(state, now, ctx)])
        log('Week-ahead posted.')
    for text, ping in nudges(state, now, ctx):
        post(api, ch, text, ping_owner=owner if ping else None)
    expire_drafts(state, now)
    if state['drafts']:
        check_reactions(api, ch, owner, state, ctx, now)
    if not state['flags'].get('setup_posted'):
        state['flags']['setup_posted'] = True
        t = setup_text(ctx)
        if t: post(api, ch, t)
    last_mail = state.get('mail_at') or ''
    if all(ctx.gmail) and ctx.key and (not last_mail or (now - dt.datetime.fromisoformat(last_mail)).total_seconds() >= 300):
        state['mail_at'] = now.isoformat()
        note = check_mail(state, now, ctx)
        if note:
            for part in chunks(note): post(api, ch, part, ping_owner=owner if ('💵' in part or '📨' in part) else None)
    new = api('GET', '/channels/%s/messages?after=%s&limit=50' % (ch['id'], state['last_id'])) or []
    for msg in sorted(new, key=lambda m: int(m['id'])):
        state['last_id'] = msg['id']
        if (msg.get('author') or {}).get('id') != owner or msg.get('type') not in (0, 19): continue
        handle(api, ch, owner, state, msg, ctx, now)
    return json.dumps(state, sort_keys=True) != before


def main(env=os.environ, api=None, clock=lambda: dt.datetime.now(CT), sleep=time.sleep, ctx=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    if not token:
        log('DISCORD_BOT_TOKEN is missing.'); return 1
    ctx = ctx or Ctx(env)
    minutes = float(env.get('RUN_MINUTES') or 14)
    poll = float(env.get('POLL_SECONDS') or 8)
    api = api or Discord(token)
    bot_id = api('GET', '/users/@me')['id']
    ch, owner, mid, state = ensure_channel(api, (env.get('OWNER_ID') or '').strip(), bot_id, ctx.fetch)
    log('Assistant on: AI %s, calendar %s, Gmail %s; %d to-dos, %d reminders, %d dates, %d packages.' % (
        'on' if ctx.key else 'OFF', 'on' if ctx.ics else 'off', 'on' if all(ctx.gmail) else 'off',
        len(state['todos']), len(state['reminders']), len(state['dates']), len(state['packages'])))
    end = time.monotonic() + minutes * 60
    saves = 0
    while True:
        try:
            if tick(api, ch, owner, state, clock(), ctx):
                save_state(api, ch['id'], mid, state); saves += 1
        except RuntimeError as e:
            log('Check failed:', str(e)[:120])
        except Exception as e:                      # never let a traceback (which could quote your data) into the public log
            log('Check failed: %s' % type(e).__name__)
        if time.monotonic() + poll >= end: break
        sleep(poll)
    log('Done: %d updates saved.' % saves)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
