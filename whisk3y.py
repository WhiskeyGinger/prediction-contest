"""🥃 Whisk3y: the bot-side tools of the owner's server assistant (the "Whisk3y" scheduled checks run by Claude).

ACTION=peek    CHANNELS="graduates, rug-wallets"  LIMIT=10   print the latest posts of PUBLIC channels as members see them
               (text, embeds, new-style cards, buttons). Private channels are refused: this repo's logs are public.
ACTION=post    TEXT="..."  ITEMS='["Make #sharp-bettors private", ...]'   post Whisk3y's report in the private 🥃┃whisk3y
               channel, as the Whisk3y bot. Items are numbered; the owner replies "do 2" / "do 1,3" / "do all" / "skip 2".
ACTION=inbox   print ONLY the owner's do/skip replies since the latest report, the numbers already confirmed, and the
               📝 jobs the owner queued through the Whisk3y bot that aren't done yet, and the bot's 🧠 memory (server
               decisions only). Nothing else is printed.
ACTION=done    TEXT="✅ #2 done: …" or "✅ Job #3 done: …"   post a short confirmation in 🥃┃whisk3y.
ACTION=preview TEXT='{"embeds":[…],"components":[…]}'   post an example card in 🥃┃whisk3y, marked "Example only".
"""
import json
import os
import re
import sys

from barkeep import SCANNER_BOT
from contest import Discord
from health import norm_channel

NAME = '🥃 Barkeep'
MARK = 'Whisk3y report'            # footer text that marks a report
GOLD = 0xD4A017
PRIVATE_VIEW = 1 << 10
CMD = re.compile(r'^\s*(?:<@!?\d+>\s*)?(do|skip)\s+((?:all)|#?\d+(?:\s*(?:,|and|&|\s)\s*#?\d+)*)\s*[.!]*\s*$', re.I)
# A ✅ or ⚠️ confirmation closes the item/job. Older ⚠️ posts went out as "✅ ⚠️ …" (done() used to add ✅ in front).
DONE = re.compile(r'^(?:✅\s*)?(?:✅|⚠\ufe0f?)\s*#(\d+)')
JOB = re.compile(r'^📝 Job #(\d+)[^:]*:\s*(.*)', re.S)
JOB_DONE = re.compile(r'^(?:✅\s*)?(?:✅|⚠\ufe0f?)\s*Job #(\d+)')


def untag(text):
    """The text without the @mention ping.py puts in front: with it, no job or confirmation was recognised."""
    return re.sub(r'^\s*<@!?\d+>\s*', '', text or '')


RELAY = '💻 Dashboard'               # the owner typed this on the owner-only dashboard; our own bot carries it over
RELAY_RE = re.compile(r'^💻 Dashboard( job)?: (.*)', re.S)


def relay_ids(env, main=None):
    """Bots whose "💻 Dashboard" messages count as the owner's: the scanner bot behind the dashboard, the Odds & Ends bot, plus
    the variable DASHBOARD_BOT_IDS."""
    ids = {SCANNER_BOT} | {i for i in re.findall(r'\d{15,22}', env.get('DASHBOARD_BOT_IDS') or '')}
    if main:
        try:
            ids.add(str(main('GET', '/users/@me')['id']))
        except (RuntimeError, KeyError):
            pass
    return ids


def owner_text(m, owner, relays=()):
    """(kind, text) when the owner wrote this message: 'chat', or 'job' from the dashboard. Anything else → (None, '')."""
    a = str((m.get('author') or {}).get('id'))
    text = m.get('content') or ''
    if a == str(owner):
        return 'chat', text
    if a in relays and not m.get('webhook_id'):     # a webhook can copy the bot's name, never its id
        r = RELAY_RE.match(text)
        if r:
            return 'job' if r.group(1) else 'chat', r.group(2)
    return None, ''


def parse_cmd(text):
    """'do 1, #3' -> ('do', [1, 3]); 'do all' -> ('do', 'all'); anything else -> None."""
    m = CMD.match(text or '')
    if not m:
        return None
    verb = m.group(1).lower()
    nums = m.group(2)
    if nums.lower() == 'all':
        return verb, 'all'
    return verb, sorted({int(n) for n in re.findall(r'\d+', nums)})


def guild(api):
    gid = api('GET', '/users/@me/guilds')[0]['id']
    return gid, api('GET', '/guilds/%s/channels' % gid)


def is_private(c, gid, chans, base_view=True):
    """True when members can't see the channel. Odds & Ends gives @everyone no View Channel at the server level
    (base_view False), so there a channel is public only when its own @everyone setting allows View."""
    def ow(x):
        return next((o for o in x.get('permission_overwrites') or [] if o.get('id') == gid), None)

    def hidden(x):
        o = ow(x)
        return bool(o) and bool(int(o.get('deny') or 0) & PRIVATE_VIEW)
    parent = next((p for p in chans if p['id'] == c.get('parent_id')), None)
    if hidden(c) or (parent is not None and hidden(parent) and not c.get('permission_overwrites')):
        return True
    if base_view:
        return False
    o = ow(c)
    return not (o and int(o.get('allow') or 0) & PRIVATE_VIEW)


def everyone_can_view(api, gid):
    """Does @everyone have View Channel server-wide? Unknown counts as no (never print a private channel)."""
    try:
        roles = api('GET', '/guilds/%s/roles' % gid) or []
        role = next((r for r in roles if isinstance(r, dict) and r.get('id') == gid), None)
        return bool(role) and bool(int(role.get('permissions') or 0) & PRIVATE_VIEW)
    except Exception:
        return False


def find(chans, name):
    key = norm_channel(name)
    hits = [c for c in chans if c.get('type') in (0, 5) and norm_channel(c['name']) == key]
    return hits[0] if len(hits) == 1 else None


def show_parts(parts, indent='  '):
    """Buttons and Components V2 cards (container, section, text, pictures) as plain lines, in the order members see them.
    A card with nothing to read is called out, so an empty one can't pass as fine."""
    out = []
    for p in parts or []:
        kind = p.get('type') or (1 if 'components' in p else 2)     # no type: the classic row of buttons
        if kind == 17:                                      # container = one framed card
            inside = show_parts(p.get('components'), indent + '  ')
            out.append(indent + '[card]')
            out += inside
            if not has_text(p):
                out.append(indent + '  (EMPTY CARD: no text)')
        elif kind == 10:                                    # text
            text = (p.get('content') or '').strip()
            if text:
                text = text[:1500] + (' … (cut here by peek)' if len(text) > 1500 else '')
                out.append(indent + text.replace('\n', '\n' + indent))
        elif kind == 2:                                     # button
            label = p.get('label') or (p.get('emoji') or {}).get('name') or '?'
            out.append('%s[button] %s → %s' % (indent, label, p.get('url') or p.get('custom_id') or '-'))
        elif kind in (11, 12):                              # thumbnail, picture gallery
            out.append('%s(picture: %s)' % (indent, 'thumbnail' if kind == 11 else '%d in gallery' % len(p.get('items') or [])))
        elif kind in (1, 9):                                # button row; section (text plus a picture or button beside it)
            out += show_parts(p.get('components'), indent)
            out += show_parts([p['accessory']] if p.get('accessory') else [], indent)
        elif kind != 14:                                    # 14 = divider line; menus and anything newer: name the type only
            out.append('%s(component type %s)' % (indent, kind))
    return out


def has_text(part):
    if part.get('type') == 10:
        return bool((part.get('content') or '').strip())
    return any(has_text(c) for c in part.get('components') or [])


def show(m):
    """One message as plain lines: who, when, text, embeds, buttons."""
    who = (m.get('author') or {}).get('username', '?') + (' (bot)' if (m.get('author') or {}).get('bot') else '')
    out = ['— %s · %s%s' % (m.get('timestamp', '')[:16].replace('T', ' '), who, ' · edited' if m.get('edited_timestamp') else '')]
    if m.get('content'):
        out.append('  ' + m['content'][:600].replace('\n', '\n  '))
    for e in m.get('embeds') or []:
        out.append('  [embed] %s' % (e.get('title') or e.get('author', {}).get('name') or '(no title)'))
        if e.get('description'):
            out.append('    ' + e['description'][:300].replace('\n', '\n    '))
        for f in e.get('fields') or []:
            out.append('    • %s: %s' % (f.get('name', ''), (f.get('value') or '')[:160].replace('\n', ' / ')))
        if e.get('image') or e.get('thumbnail'):
            out.append('    (picture: %s)' % ('image' if e.get('image') else 'thumbnail'))
    out += show_parts(m.get('components'))
    if m.get('attachments'):
        out.append('  (%d attachment%s)' % (len(m['attachments']), '' if len(m['attachments']) == 1 else 's'))
    if m.get('type') == 6:
        out.append('  (pin notice)')
    elif not (m.get('content') or m.get('embeds') or m.get('components') or m.get('attachments')):
        out.append('  (empty: if every post looks empty, Message Content Intent is off)')
    return out


def peek(api, names, limit):
    gid, chans = guild(api)
    base_view = everyone_can_view(api, gid)
    for n in names:
        c = find(chans, n)
        if not c:
            print('#%s: no single channel by that name' % n)
            continue
        if is_private(c, gid, chans, base_view):
            print('#%s: private channel, not shown (this repo\'s logs are public)' % c['name'])
            continue
        msgs = api('GET', '/channels/%s/messages?limit=%d' % (c['id'], limit)) or []
        print('\n=== #%s (%d latest, newest first) ===' % (c['name'], len(msgs)))
        for m in msgs:
            print('\n'.join(show(m)))
    return 0


def report_channel(api):
    gid, chans = guild(api)
    c = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == 'whisk3y'), None)
    if not c:
        raise RuntimeError('the 🥃┃whisk3y channel doesn\'t exist yet (the Whisk3y bot makes it on its first run)')
    return c


ITEM_MAX, FIELD_MAX, EMBED_MAX = 300, 1024, 6000   # Discord: 1024 characters a field, 6000 an embed


def item_fields(items):
    """The numbered items, spread over as many 'Need your OK' fields as they need, so none is cut off. (Before
    2026-12-31 they shared one 1024-character field, and items 7+ of a long report were lost, for the owner and inbox.)"""
    fields, lines = [], []
    for i, t in enumerate(items):
        t = ' '.join(str(t).split())
        line = '**#%d** %s' % (i + 1, t if len(t) <= ITEM_MAX else t[:ITEM_MAX - 1] + '…')
        if lines and len('\n'.join(lines + [line])) > FIELD_MAX:
            fields.append(lines)
            lines = []
        lines.append(line)
    if lines:
        fields.append(lines)
    return [{'name': 'Need your OK', 'value': '\n'.join(f), 'inline': False} for f in fields]


def report_embed(text, items):
    fields = item_fields(items)
    if items:
        fields.append({'name': 'How to answer', 'value': 'Reply here: `do 2`, `do 1,3`, `do all` or `skip 2`. '
                       'I pick it up within 2 hours and confirm here.', 'inline': False})
    used = len(NAME) + len(MARK) + sum(len(f['name']) + len(f['value']) for f in fields)
    room = min(4000, EMBED_MAX - used - 10)
    desc = text if len(text) <= room else text[:room - 1] + '…'
    return {'author': {'name': NAME}, 'color': GOLD, 'description': desc, 'fields': fields,
            'footer': {'text': MARK}}


def post_report(api, text, items, owner=''):
    c = report_channel(api)
    body = {'embeds': [report_embed(text, items)], 'allowed_mentions': {'users': [owner]} if owner else {'parse': []}}
    if owner:                                      # 🔔 always @mention the owner, OK needed or not
        body['content'] = ('<@%s> Barkeep needs your OK on %d thing%s.' % (owner, len(items), '' if len(items) == 1 else 's')
                           if items else '<@%s> 🥃 Barkeep\'s report is in.' % owner)
    api('POST', '/channels/%s/messages' % c['id'], body)
    print('report posted (%d items)' % len(items))
    return 0


def is_report(m, bot_id):
    return (m.get('author') or {}).get('id') == bot_id and any((e.get('footer') or {}).get('text') == MARK for e in m.get('embeds') or [])


def inbox(api, owner, relays=()):
    """The owner's do/skip replies since the latest report, and the numbers already confirmed. Prints nothing else."""
    c = report_channel(api)
    bot_id = api('GET', '/users/@me')['id']
    msgs = sorted(api('GET', '/channels/%s/messages?limit=100' % c['id']) or [], key=lambda m: int(m['id']))
    start = max((i for i, m in enumerate(msgs) if is_report(m, bot_id)), default=None)
    if start is None:
        print('INBOX_JSON ' + json.dumps({'report': None, 'do': [], 'skip': [], 'confirmed': [], 'jobs': open_jobs(msgs, bot_id),
                                          'memory': memory(api, c)},
                                         ensure_ascii=False))
        return 0
    rep = msgs[start]['embeds'][0]
    items = [line for f in rep.get('fields') or [] if f.get('name') == 'Need your OK' for line in f['value'].split('\n')]
    n_items = len(items)
    do, skip, confirmed = set(), set(), set()
    for m in msgs[start + 1:]:
        a = (m.get('author') or {}).get('id')
        text = m.get('content') or ''
        kind, said = owner_text(m, owner, relays)
        if kind:
            cmd = parse_cmd(said) if kind == 'chat' else None
            if cmd:
                nums = set(range(1, n_items + 1)) if cmd[1] == 'all' else {n for n in cmd[1] if 1 <= n <= n_items}
                (do if cmd[0] == 'do' else skip).update(nums)
                (skip if cmd[0] == 'do' else do).difference_update(nums)
        elif a == bot_id and DONE.match(untag(text)):
            confirmed.add(int(DONE.match(untag(text)).group(1)))
    print('INBOX_JSON ' + json.dumps({'report': msgs[start]['timestamp'], 'items': items, 'do': sorted(do - confirmed),
                                      'skip': sorted(skip), 'confirmed': sorted(confirmed), 'jobs': open_jobs(msgs, bot_id),
                                      'memory': memory(api, c)},
                                     ensure_ascii=False))
    return 0


def memory(api, c):
    """The Whisk3y bot's long-term memory (server decisions only); its message id is in the channel topic."""
    m = re.search(r'memory (\d+)', c.get('topic') or '')
    if not m:
        return ''
    try:
        e = (api('GET', '/channels/%s/messages/%s' % (c['id'], m.group(1))).get('embeds') or [{}])[0]
    except RuntimeError:
        return ''
    text = e.get('description') or ''
    return '' if text.startswith('_Nothing yet') else text


def open_jobs(msgs, bot_id):
    """📝 jobs the owner queued through the Whisk3y bot that have no ✅/⚠️ Job #N confirmation yet."""
    jobs, closed = {}, set()
    for m in msgs:
        if (m.get('author') or {}).get('id') != bot_id:
            continue
        text = untag(m.get('content'))
        j, d = JOB.match(text), JOB_DONE.match(text)
        if j:
            jobs[int(j.group(1))] = j.group(2)[:1500]
        elif d:
            closed.add(int(d.group(1)))
    return [{'job': n, 'text': t} for n, t in sorted(jobs.items()) if n not in closed]


def preview(api, text):
    """Post an example card (a Discord message body as JSON) in the private 🥃┃whisk3y channel, marked as an example."""
    body = json.loads(text or '{}')
    v2 = isinstance(body, dict) and bool(int(body.get('flags') or 0) & (1 << 15))
    if not isinstance(body, dict) or not (body.get('embeds') or (v2 and body.get('components'))):
        raise RuntimeError('TEXT must be a JSON message body with embeds (or a components-v2 card)')
    c = report_channel(api)
    note = '🧪 **Example only** — fictional token and numbers, not a real call. Preview of a new card design.'
    if v2:                                         # components-v2 messages can't carry content/embeds: the note is a text block
        api('POST', '/channels/%s/messages' % c['id'], {'flags': 1 << 15, 'allowed_mentions': {'parse': []},
            'components': [{'type': 10, 'content': note}] + body['components'][:4]})
        print('preview posted (components v2)')
        return 0
    msg = {'content': (note + ('\n' + body['content'] if body.get('content') else ''))[:1900],
           'embeds': body['embeds'][:2], 'allowed_mentions': {'parse': []}}
    if body.get('components'):
        msg['components'] = body['components'][:2]
    api('POST', '/channels/%s/messages' % c['id'], msg)
    print('preview posted')
    return 0


def done(api, text, owner=''):
    c = report_channel(api)
    text = text if text.startswith(('✅', '⚠')) else '✅ ' + text
    body = {'content': text[:1900], 'allowed_mentions': {'parse': []}}
    if owner:                                      # 🔔 @mention the owner
        body = {'content': '<@%s> %s' % (owner, text[:1900]), 'allowed_mentions': {'users': [owner]}}
    api('POST', '/channels/%s/messages' % c['id'], body)
    print('confirmation posted')
    return 0


def main(env=os.environ, api=None):
    if not env.get('DISCORD_BOT_TOKEN'):
        print('DISCORD_BOT_TOKEN is missing.')
        return 1
    action = (env.get('ACTION') or '').strip().lower()
    # Reports, replies and confirmations come from the Whisk3y bot itself when it exists; peek uses the Odds & Ends bot.
    who = (env.get('WHISK3Y_BOT_TOKEN') or '').strip() if action in ('post', 'inbox', 'done', 'preview') else ''
    api = api or Discord(who or env['DISCORD_BOT_TOKEN'])
    owner = (env.get('OWNER_ID') or '').strip()
    if action == 'peek':
        names = [n.strip() for n in (env.get('CHANNELS') or '').split(',') if n.strip()]
        return peek(api, names, max(1, min(int(env.get('LIMIT') or 10), 50)))
    if action == 'post':
        items = json.loads(env.get('ITEMS') or '[]')
        return post_report(api, env.get('TEXT') or '', [str(i) for i in items][:15], owner)
    if action in ('inbox', 'done') and not owner:  # no STATUS_PING_USER_ID variable: the server owner is the owner
        gid0 = api('GET', '/users/@me/guilds')[0]['id']
        owner = str(api('GET', '/guilds/%s' % gid0).get('owner_id') or '')
    if action == 'inbox':
        return inbox(api, owner, relay_ids(env, Discord(env['DISCORD_BOT_TOKEN']) if who else None))
    if action == 'done':
        return done(api, env.get('TEXT') or '', '' if (env.get('OWNER_PINGS') or '').strip().lower() == 'off' else owner)
    if action == 'preview':
        return preview(api, env.get('TEXT') or '')
    print('ACTION must be peek, post, inbox, done or preview.')
    return 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s' % str(e)[:300])
        sys.exit(1)
