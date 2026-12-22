"""🗂️ One-time Odds & Ends channel layout: matching names, emoji prefixes, divider categories and a clean order.

Run "Server layout" (layout.yml) by hand. mode=plan (default) only prints what would change. mode=apply makes the
changes; it needs the bot to have **Manage Channels** (give it, run, then you can take it away again).
Channels are matched by ID, so it is safe to run twice: anything already right is skipped. Webhooks, onboarding,
roles and permissions are tied to channel IDs and keep working. Private channels the bot can't see are left alone.
It also creates the 📊┃dashboard channel (read-only for members, the bot can post) if it doesn't exist.

Dec 2026 reorganize:
- 🐸 CRYPTO section with 🎓┃graduates (meme radar's members channel, read-only). If the channel has no webhook yet, apply
  adds one and DMs the link to the owner to save in meme-radar as DISCORD_GRADUATES_WEBHOOK (the link is never logged).
- Private sections at the bottom (PRIVATE_SECTIONS): 🏠 PERSONAL, 🧪 TEST LAB (default for any private channel not
  named elsewhere) and 🛠️ ADMIN (system-status, error-log, mod-log, bump). Permissions kept, and '🪤-name' style names
  become '🪤┃name' to match the rest. The bot only sees private channels with Administrator.
- 🏅┃proven-creators joins 🐸 CRYPTO next to the other data collectors (Dec 2026), public and read-only for members like them.
- 🕵️┃rug-wallets in 🐸 CRYPTO, made read-only for members. A second #system-status is deleted, but only when the other
  copy is clearly the one in use (it has the webhook; the extra has none and no post in 7 days).
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

from health import find_section, plain_name

API = 'https://discord.com/api/v10'
UA = 'OddsAndEnds-layout'
MANAGE_CHANNELS = 1 << 4
SEND, VIEW, EMBED, HISTORY = 1 << 11, 1 << 10, 1 << 14, 1 << 16

# (category id or None to create, category name, [(channel id, 'NEW:name' or 'NAME:name', channel name)]) in display order.
# 'NAME:name' = an existing channel found by name; it is never created, and if it is private it stays private (KEEP_PRIVATE).
LAYOUT = [
    ('1575982243640250368', 'START HERE', [
        ('1575717969584193627', 'welcome'),
        ('1575720547289927740', 'rules'),
        ('NEW:dashboard', 'dashboard'),
        ('1575908492089233638', 'weekly-recap'),
        ('NAME:learn', 'learn')]),
    # KALSHI section and its channels deleted 2026-12-20 (owner: Kalshi on hold, focus on crypto).
    ('1575988410437337108', 'SMART MONEY', [
        ('1575883322318659664', 'insider-buys'),
        ('1575903004924846141', 'congress-trades')]),
    ('1575912951620046935', 'SPORTS', [
        ('1576112997120876635', 'crunch-time'),
        ('1576591286654337075', 'live-scores'),
        ('1575913165261119538', 'pick’em-contest'),
        ('NAME:fantasy-football', 'fantasy-football')]),   # public, read-only for members since 2026-12-13 (owner approved)
    (None, 'FREEBIES', [
        ('1575707467101241384', 'free-games'),
        ('1575711604778205324', 'lottery-value')]),
    # Dec 13: WHISK3Y Blueprint V2 (owner-approved) moved the crypto member channels into its own sections. Only the
    # channels this tool already managed are listed there; the blueprint's other channels are left alone.
    # Dec 17: the owner removed MEMECOIN SCANNERS and put graduates back in CRYPTO; the layout keeps that.
    ('1578507685068931254', 'CRYPTO', [
        ('NEW:graduates', 'graduates'),
        ('NAME:meme-scanner', 'meme-scanner')]),                     # private bot feed, stays private
    ('1581329047047114832', 'ON-CHAIN INTELLIGENCE', [
        ('1578611799551377459', 'rug-wallets'),
        ('1578908549679939625', 'smart-money'),
        ('NAME:proven-creators', 'proven-creators')]),
    ('1575721416286797855', 'COMMUNITY', [
        ('1575721873210343495', 'general'),                       # Blueprint V2 name (was general-chat)
        ('NAME:support', 'support'),                               # Blueprint V2: support joins COMMUNITY
        ('1464130009844158472', 'updates'),
        ('1575722248491245648', 'pick-talk'),
        ('1575722330678894735', 'wins-and-losses'),
        ('1575722409837731900', 'suggestions'),
        ('1575722496634781697', 'off-topic'),
        ('NAME:ask-whisk3y', 'ask-whisk3y'),
        ('NAME:league', 'league')]),
]
# Private sections at the bottom (hidden from everyone; you and the bot only). Every private text channel the bot can
# see that LAYOUT doesn't place lands in one of these by name; anything not listed goes to 🧪 TEST LAB, so new practice
# or test channels end up there automatically. Dec 2026: replaces the single 🔒 LAB dump.
LAB = 'TEST LAB'
PRIVATE_SECTIONS = [
    ('1576719640564998144', 'PERSONAL', {'my-teams', 'my-assistant'}),
    ('1576703359526637709', LAB, None),
    ('1578507686637473924', 'ADMIN', {'system-status', 'error-log', 'mod-log', 'bump', 'whisk3y', 'scanner-health'}),
]
PRIVATE_NAMES = {name for _, name, _ in PRIVATE_SECTIONS}
# Public channels that must be read-only for members (they can view, read history and react, not type).
READ_ONLY = {'1578611799551377459', '1578908549679939625', 'NAME:proven-creators', 'NAME:fantasy-football'}
READ_ONLY_ALLOW = (1 << 10) | (1 << 16) | (1 << 6)
# Private practice channels that sit in a public section: moved without ever becoming visible to members.
KEEP_PRIVATE = {'meme-scanner'}
# The owner's Blueprint V2 sections (Dec 13). Private channels the owner placed in them (e.g. the planned #bundle-alerts and
# the six KALSHI INTELLIGENCE channels) stay where they are instead of being swept into 🧪 TEST LAB (2026-12-18).
BLUEPRINT_SECTIONS = {'1581329042290901142',   # PREMIUM INTELLIGENCE
                      '1581329291881357438',   # LIVE INTELLIGENCE
                      '1581329047047114832',   # ON-CHAIN INTELLIGENCE
                      '1581329289901637685',   # KALSHI INTELLIGENCE
                      '1581329296096497788'}   # PERFORMANCE CENTER
# Only one #system-status should exist. Extras are deleted on apply, but only when the bot can prove which one is in use.
SINGLE = 'system-status'
ADMIN_ID = '1578507686637473924'   # 🛠️ ADMIN; only private copies there count
TOPICS = {'NEW:dashboard': 'Live boards that update themselves every hour.',
          'NEW:graduates': '🎓 Coins that just left Pump.fun, checked for safety. Paper signals only: nothing here is financial advice.'}
GRAD_HOOK_NAME = 'Odds & Ends · Graduates'


def is_private(c, everyone_id):
    return any(o.get('id') == everyone_id and int(o.get('deny') or 0) & VIEW for o in c.get('permission_overwrites') or [])


def lab_name(name):
    """Private channels keep their name, minus any emoji (owner, 2026-12-18): '🪤┃resting-orders' -> 'resting-orders'."""
    return plain_name(name) or name


def norm(name):
    n = (name or '').split('┃')[-1].lower()
    return re.sub(r'[^a-z0-9-]', '', n).strip('-')


def section_for(name):
    for _, sec, names in PRIVATE_SECTIONS:
        if names and norm(name) in names:
            return sec
    return LAB


def full_layout(guild_channels, everyone_id=None, layout=LAYOUT, skip=()):
    """LAYOUT plus the private sections: private text channels the bot can see that LAYOUT doesn't place, sorted into
    🏠 PERSONAL / 🧪 TEST LAB / 🛠️ ADMIN. skip = channel ids to leave out (about to be deleted)."""
    if not everyone_id:
        return list(layout)
    placed = {cid for _, _, chs in layout for cid, _ in chs}
    placed_names = {cid.split(':', 1)[1] for _, _, chs in layout for cid, _ in chs if cid[:4] in ('NEW:', 'NAME')}
    cats = {c['id']: c for c in guild_channels if c.get('type') == 4}
    groups = {sec: [] for _, sec, _ in PRIVATE_SECTIONS}
    for c in sorted(guild_channels, key=lambda c: (cats.get(c.get('parent_id'), {}).get('position', 0), c.get('position', 0))):
        if c.get('type') != 0 or c['id'] in placed or c['id'] in skip or any(n in c['name'] for n in placed_names) or \
                norm(c['name']) in placed_names:
            continue
        parent = cats.get(c.get('parent_id'))
        if c.get('parent_id') in BLUEPRINT_SECTIONS:
            continue                                   # the owner's Blueprint V2 place wins
        if is_private(c, everyone_id) or (parent and is_private(parent, everyone_id) and not c.get('permission_overwrites')):
            groups[section_for(c['name'])].append((c['id'], lab_name(c['name'])))
    out = list(layout)
    for cat_id, sec, _ in PRIVATE_SECTIONS:
        if groups[sec] or cat_id in cats:
            out.append((cat_id, sec, groups[sec]))
    return out


def extra_singles(api, guild_channels, now_ms=None):
    """Extra #system-status channels that are safe to delete: ([(id, name, why)], note). Only deletes when exactly one
    copy has a webhook (the health checker posts through one) and the others have no webhook and no post in 7 days."""
    copies = [c for c in guild_channels if c.get('type') == 0 and norm(c['name']) == SINGLE
              and c.get('parent_id') in (None, ADMIN_ID)]   # the public PERFORMANCE CENTER #system-status is never a duplicate
    if len(copies) < 2:
        return [], ''
    now_ms = now_ms if now_ms is not None else time.time() * 1000
    info = []
    for c in copies:
        hooks = api('GET', '/channels/%s/webhooks' % c['id'])
        last = c.get('last_message_id')
        age_days = (now_ms - ((int(last) >> 22) + 1420070400000)) / 86400000 if last else None
        info.append((c, len(hooks), age_days))
    used = [i for i in info if i[1]]
    if len(used) != 1:
        return [], 'found %d #%s channels but %d have webhooks, so none were deleted' % (len(copies), SINGLE, len(used))
    out, kept = [], []
    for c, hooks, age in info:
        if c is used[0][0]:
            continue
        if age is not None and age < 7:
            kept.append('#%s %s (posted %.1f days ago)' % (c['name'], c['id'], age))
        else:
            out.append((c['id'], c['name'], 'no webhook, ' + ('never posted in' if age is None else 'last post %d days ago' % age)))
    return out, ('kept ' + ', '.join(kept) if kept else '')


class Discord:
    def __init__(self, token, opener=urllib.request.urlopen, sleep=time.sleep):
        self.token, self.opener, self.sleep = token, opener, sleep

    def __call__(self, method, path, body=None, reason='Odds & Ends layout'):
        for _ in range(5):
            req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                         headers={'Authorization': 'Bot ' + self.token, 'User-Agent': UA,
                                                  'Content-Type': 'application/json', 'X-Audit-Log-Reason': reason})
            try:
                with self.opener(req, timeout=30) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    try:
                        wait = float(json.loads(e.read()).get('retry_after', 2))
                    except ValueError:
                        wait = 2
                    self.sleep(min(wait, 60) + 0.5)
                    continue
                try:
                    detail = e.read().decode('utf-8', 'replace')[:400]
                except Exception:
                    detail = ''
                raise RuntimeError('Discord %s on %s %s %s' % (e.code, method, path.split('?')[0], detail))
        raise RuntimeError('Discord kept rate-limiting %s' % path)


def plan(guild_channels, layout=None, everyone_id=None):
    """List of steps: ('rename', id, old, new) / ('create_category', name) / ('create_channel', key, name, cat_key) /
    ('move', id, name, cat_key). cat_key is a category id or 'NEW:<name>'. Positions are set at the end."""
    layout = layout if layout is not None else full_layout(guild_channels, everyone_id)
    by_id = {c['id']: c for c in guild_channels}
    steps = []
    for cat_id, cat_name, chans in layout:
        if cat_id and cat_id in by_id:
            key = cat_id
            if by_id[cat_id]['name'] != cat_name:
                steps.append(('rename', cat_id, by_id[cat_id]['name'], cat_name))
        else:
            existing = find_section(guild_channels, cat_name)
            key = existing['id'] if existing else 'NEW:' + cat_name
            if not existing:
                steps.append(('create_category', cat_name))
        for ch_id, ch_name in chans:
            if ch_id.startswith('NAME:'):
                found = [c for c in guild_channels if c.get('type') == 0 and norm(c['name']) == ch_id[5:]]
                if len(found) != 1:
                    steps.append(('missing', ch_id, ch_name))
                    continue
                c = found[0]
                if c['name'] != ch_name:
                    steps.append(('rename', c['id'], c['name'], ch_name))
                if c.get('parent_id') != key:
                    if ch_id[5:] in KEEP_PRIVATE and everyone_id and not is_private(c, everyone_id):
                        # private only through its old section: give it its own lock before it moves
                        parent = by_id.get(c.get('parent_id')) or {}
                        steps.append(('keep_private', c['id'], ch_name, parent.get('permission_overwrites') or []))
                    steps.append(('move', c['id'], ch_name, key))
                if ch_id in READ_ONLY and everyone_id and not is_read_only(c, everyone_id):
                    steps.append(lock_step(c, ch_name, by_id, everyone_id))
                continue
            if ch_id.startswith('NEW:'):
                base = ch_id[4:]
                existing = next((c for c in guild_channels if c.get('type') == 0 and base in c['name']), None)
                if existing:
                    if existing['name'] != ch_name:
                        steps.append(('rename', existing['id'], existing['name'], ch_name))
                    if existing.get('parent_id') != key:
                        steps.append(('move', existing['id'], ch_name, key))
                else:
                    steps.append(('create_channel', ch_id, ch_name, key))
                continue
            c = by_id.get(ch_id)
            if not c:
                steps.append(('missing', ch_id, ch_name))
                continue
            if c['name'] != ch_name:
                steps.append(('rename', ch_id, c['name'], ch_name))
            if c.get('parent_id') != key:
                steps.append(('move', ch_id, ch_name, key))
            if ch_id in READ_ONLY and everyone_id and not is_read_only(c, everyone_id):
                steps.append(lock_step(c, ch_name, by_id, everyone_id))
    return steps


def hidden(c, by_id, everyone_id):
    """True when members can't see the channel: its own @everyone lock hides it, or it has no @everyone setting of its
    own and its section hides it."""
    if is_private(c, everyone_id):
        return True
    if any(o.get('id') == everyone_id for o in c.get('permission_overwrites') or []):
        return False
    return is_private(by_id.get(c.get('parent_id')) or {}, everyone_id)


def lock_step(c, ch_name, by_id, everyone_id):
    """('lock', id, name) for a channel members can see; ('stay_private', id, name) for one the owner hid. A lock gives
    @everyone View, so locking a hidden channel would make it public: that needs the owner's OK (server-change), never
    the layout tool (2026-12-21: rug-wallets, smart-money, proven-creators and fantasy-football are private now)."""
    return ('stay_private' if hidden(c, by_id, everyone_id) else 'lock', c['id'], ch_name)


def is_read_only(c, everyone_id):
    ow = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == everyone_id), None)
    return bool(ow) and int(ow.get('deny') or 0) & SEND and (int(ow.get('allow') or 0) & READ_ONLY_ALLOW) == READ_ONLY_ALLOW


def empty_duplicates(guild_channels, layout, steps):
    """Extra copies of a section (same name as a layout section, different id) that are empty once this run's moves are
    done: [('delete_category', id, name)]. A copy that still holds anything is left alone."""
    used = {cid for cid, _, _ in layout if cid}
    names = {name for _, name, _ in layout}
    moving = {st[1] for st in steps if st[0] == 'move'}
    out = []
    for c in guild_channels:
        if c.get('type') != 4 or c['name'] not in names or c['id'] in used:
            continue
        if not any(c['id'] == cid for cid, _, _ in layout) and not any(
                x.get('parent_id') == c['id'] and x['id'] not in moving for x in guild_channels):
            if any(x['name'] == c['name'] and x['id'] in used for x in guild_channels if x.get('type') == 4):
                out.append(('delete_category', c['id'], c['name']))
    return out


def describe(step):
    kind = step[0]
    if kind == 'delete_category':
        return 'delete   empty extra copy of the %s section' % step[2]
    if kind == 'rename':
        return 'rename   %s  →  %s' % (step[2], step[3])
    if kind == 'create_category':
        return 'new category  %s%s' % (step[1], '  (private: only you and the bot)' if step[1] in PRIVATE_NAMES else '')
    if kind == 'lock':
        return 'lock     %s  read-only for members (they can still read and react)' % step[2]
    if kind == 'stay_private':
        return 'keep     %s  private (hidden from members, so not made read-only; ask the owner to make it public)' % step[2]
    if kind == 'keep_private':
        return 'private  %s  stays hidden from members after the move' % step[2]
    if kind == 'delete':
        return 'delete   #%s  (%s)' % (step[2], step[3])
    if kind == 'create_channel':
        return 'new channel  %s  (read-only for members)' % step[2]

    if kind == 'move':
        return 'move     %s  into its new section' % step[2]
    if step[1].startswith('NAME:'):
        return 'skip     %s (no single channel by that name)' % step[2]
    return 'skip     %s (channel %s not found; was it deleted?)' % (step[2], step[1])


def step_name(step):
    """The channel a step is about, without its emoji prefix ('' for steps that aren't about one channel)."""
    if step[0] == 'rename':
        return norm(step[3])
    if step[0] in ('move', 'keep_private', 'lock'):
        return norm(step[2])
    return ''


def only_steps(steps, only):
    """Just the steps for the channels named in ONLY (no new channels/categories, no deletes)."""
    return [s for s in steps if step_name(s) in only] if only else steps


def apply(api, gid, guild_channels, steps, bot_role_id, everyone_id, layout=None, only=None):
    layout = layout if layout is not None else full_layout(guild_channels, everyone_id)
    made = {}
    for s in steps:
        if s[0] == 'create_category':
            body = {'name': s[1], 'type': 4}
            if s[1] in PRIVATE_NAMES:   # private like the channels it holds: hidden from everyone, the bot keeps access
                body['permission_overwrites'] = [{'id': everyone_id, 'type': 0, 'allow': '0', 'deny': str(VIEW)}] + (
                    [{'id': bot_role_id, 'type': 0, 'allow': str(VIEW | SEND | EMBED | HISTORY), 'deny': '0'}] if bot_role_id else [])
            c = api('POST', '/guilds/%s/channels' % gid, body)
            made['NEW:' + s[1]] = c['id']
            print('created category', s[1])
    for s in steps:
        if s[0] == 'rename':
            api('PATCH', '/channels/%s' % s[1], {'name': s[3]})
            print('renamed', s[2], '→', s[3])
        elif s[0] == 'create_channel':
            parent = made.get(s[3], s[3])
            ow = [{'id': everyone_id, 'type': 0, 'allow': str(VIEW | HISTORY), 'deny': str(SEND)}]
            if bot_role_id:
                ow.append({'id': bot_role_id, 'type': 0, 'allow': str(VIEW | SEND | EMBED | HISTORY), 'deny': '0'})
            c = api('POST', '/guilds/%s/channels' % gid, {'name': s[2], 'type': 0, 'parent_id': parent, 'permission_overwrites': ow,
                                                          'topic': TOPICS.get(s[1], '')})
            made[s[1]] = c['id']
            print('created', s[2])
        elif s[0] == 'keep_private':
            ow = [o for o in s[3] if o.get('id') != everyone_id]
            ow.insert(0, {'id': everyone_id, 'type': 0, 'allow': '0', 'deny': str(VIEW)})
            if bot_role_id and not any(o.get('id') == bot_role_id for o in ow):
                ow.append({'id': bot_role_id, 'type': 0, 'allow': str(VIEW | SEND | EMBED | HISTORY), 'deny': '0'})
            api('PATCH', '/channels/%s' % s[1], {'permission_overwrites': ow})
            print('kept', s[2], 'private')
        elif s[0] == 'lock':
            ow = [o for o in (next((c for c in guild_channels if c['id'] == s[1]), {}).get('permission_overwrites') or [])
                  if o.get('id') != everyone_id]
            ow.insert(0, {'id': everyone_id, 'type': 0, 'allow': str(READ_ONLY_ALLOW), 'deny': str(SEND)})
            api('PATCH', '/channels/%s' % s[1], {'permission_overwrites': ow})
            print('locked', s[2], '(read-only for members)')
    # Order: categories top to bottom, channels inside each, moving any channel into its section (permissions kept).
    positions = []
    # Sections the layout doesn't know (e.g. the owner's Blueprint V2 sections) keep their place: when any exist, section
    # order is left alone and only channels inside the known sections are ordered.
    known = {x for cat_id, cat_name, _ in layout for x in (cat_id, cat_name) if x}
    foreign = [c['name'] for c in guild_channels if c.get('type') == 4 and c['id'] not in known and c['name'] not in known]
    if foreign and not only:
        print('left the section order alone: %d sections are not in the layout (%s)' % (len(foreign), ', '.join(foreign)))
    for i, (cat_id, cat_name, chans) in enumerate(layout):
        key = cat_id if cat_id and any(c['id'] == cat_id for c in guild_channels) else None
        if not key:
            key = made.get('NEW:' + cat_name) or (find_section(guild_channels, cat_name) or {}).get('id')
        if not key:
            continue
        if not only and not foreign:
            positions.append({'id': key, 'position': i})
        for j, (ch_id, ch_name) in enumerate(chans):
            if only and norm(ch_name) not in only:
                continue
            real = made.get(ch_id, ch_id)
            if real.startswith('NAME:'):
                real = next((c['id'] for c in guild_channels if c.get('type') == 0 and norm(c['name']) == real[5:]), None)
            elif real.startswith('NEW:'):
                real = next((c['id'] for c in guild_channels if c.get('type') == 0 and real[4:] in c['name']), None)
            if real and (real in made.values() or any(c['id'] == real for c in guild_channels)):
                positions.append({'id': real, 'position': j, 'parent_id': key, 'lock_permissions': False})
    try:
        api('PATCH', '/guilds/%s/channels' % gid, positions)
        print('order set for', len(positions), 'categories and channels')
    except RuntimeError as e:
        # Discord can refuse the all-at-once reorder; do it one by one instead (slower, same result).
        print('bulk reorder refused (%s); setting the order one channel at a time' % e)
        failed = []
        for p in positions:
            body = {k: v for k, v in p.items() if k != 'id'}
            try:
                api('PATCH', '/channels/%s' % p['id'], body)
            except RuntimeError as e2:
                failed.append('%s (%s)' % (p['id'], str(e2)[:80]))
        print('order set one by one;', 'all done' if not failed else 'could not place: ' + ', '.join(failed))
    return made


def graduates_channel(chans, made):
    if made.get('NEW:graduates'):
        return made['NEW:graduates']
    return next((c['id'] for c in chans if c.get('type') == 0 and 'graduates' in c['name']), None)


def ensure_graduates_hook(api, gid, chan_id, owner):
    """Add a webhook to #graduates if it has none and DM the link to the owner. Returns what happened."""
    hooks = [h for h in api('GET', '/channels/%s/webhooks' % chan_id) if h.get('token')]
    if hooks:
        return 'webhook already there'
    if not owner:
        owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    if not owner:
        return 'no webhook yet and no one to DM it to (set the STATUS_PING_USER_ID variable)'
    hook = api('POST', '/channels/%s/webhooks' % chan_id, {'name': GRAD_HOOK_NAME})
    url = 'https://discord.com/api/webhooks/%s/%s' % (hook['id'], hook['token'])
    dm = api('POST', '/users/@me/channels', {'recipient_id': owner})
    api('POST', '/channels/%s/messages' % dm['id'], {'allowed_mentions': {'parse': []}, 'content': (
        '🎓 **#graduates is ready.** Save this webhook link as a GitHub secret so meme radar can post there:\n\n'
        '1. GitHub → **meme-radar** → Settings → Secrets and variables → Actions → **New repository secret**\n'
        '2. Name: `DISCORD_GRADUATES_WEBHOOK`\n3. Secret: the link below\n\n%s\n\n'
        '_Anyone with this link can post in the channel, so don\'t share it. Delete this DM after saving it._' % url)})
    return 'webhook created; link sent to you by DM (not shown here)'


def main(env=os.environ, api=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    mode = (env.get('MODE') or 'plan').lower()
    if not token:
        print('DISCORD_BOT_TOKEN is missing.')
        return 1
    api = api or Discord(token)
    gid = api('GET', '/users/@me/guilds')[0]['id']
    chans = api('GET', '/guilds/%s/channels' % gid)
    if find_section(chans, 'PRIVATE SCANNER OPERATIONS'):   # Dec 21 reorganization: this older layout would undo it
        print('This older layout is retired. Use Server change with action whisk3y-layout. Nothing was changed.')
        return 0
    try:
        dupes, note = extra_singles(api, chans)
    except RuntimeError as e:
        dupes, note = [], 'could not check the #%s copies (%s)' % (SINGLE, str(e)[:100])
    lay = full_layout(chans, gid, skip={d[0] for d in dupes})
    steps = plan(chans, lay, gid) + [('delete',) + d for d in dupes]
    only = {norm(n) for n in (env.get('ONLY') or '').split(',') if n.strip()}
    if only:
        steps = only_steps(steps, only)
        note = ''
        print('Only these channels: ' + ', '.join(sorted(only)))
    steps += empty_duplicates(chans, lay, steps)
    print('Plan (%d changes):' % len([s for s in steps if s[0] not in ('missing', 'stay_private')]))
    if note:
        print('  #%s: %s' % (SINGLE, note))
    for s in steps:
        print('  ' + describe(s))
    grad = graduates_channel(chans, {})
    print('  🎓 graduates webhook: checked on apply (added and DMed to you if missing)')
    if not steps and not grad:
        print('  nothing to change: the layout is already in place.')
        return 0
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to make these changes (the bot needs Manage Channels).')
        return 0
    me = api('GET', '/users/@me')
    member = api('GET', '/guilds/%s/members/%s' % (gid, me['id']))
    roles = {r['id']: r for r in api('GET', '/guilds/%s/roles' % gid)}
    perms = int(roles[gid]['permissions'])
    for rid in member.get('roles', []):
        perms |= int(roles.get(rid, {}).get('permissions', 0))
    if not perms & (MANAGE_CHANNELS | 8):
        print('\nThe bot needs Manage Channels first: Server Settings > Roles > Odds & Ends Bot > Manage Channels: on. Nothing was changed.')
        return 1
    bot_role = next((rid for rid in member.get('roles', []) if roles.get(rid, {}).get('managed')), None) or \
        (member.get('roles') or [None])[0]
    for d in [s for s in steps if s[0] == 'delete']:
        api('DELETE', '/channels/%s' % d[1])
        print('deleted #%s (%s)' % (d[2], d[3]))
    steps = [s for s in steps if s[0] != 'delete']
    dup_cats = [s for s in steps if s[0] == 'delete_category']
    steps = [s for s in steps if s[0] != 'delete_category']
    made = apply(api, gid, chans, steps, bot_role, gid, lay, only) if steps else {}
    for d in dup_cats:
        api('DELETE', '/channels/%s' % d[1])
        print('deleted the empty extra %s section' % d[2])
    grad = graduates_channel(chans, made or {})
    if grad:
        try:
            print('🎓 graduates:', ensure_graduates_hook(api, gid, grad, env.get('OWNER_ID', '')))
        except RuntimeError as e:
            print('🎓 graduates webhook not added (%s); the bot needs Manage Webhooks. Run again to retry.' % str(e)[:120])
    print('\nDone. You can turn Manage Channels / Administrator off again for the bot.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Anything above this line was already changed; run again to finish (it skips what is done).' % e)
        sys.exit(1)
