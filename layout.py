"""🗂️ One-time Odds & Ends channel layout: matching names, emoji prefixes, divider categories and a clean order.

Run "Server layout" (layout.yml) by hand. mode=plan (default) only prints what would change. mode=apply makes the
changes; it needs the bot to have **Manage Channels** (give it, run, then you can take it away again).
Channels are matched by ID, so it is safe to run twice: anything already right is skipped. Webhooks, onboarding,
roles and permissions are tied to channel IDs and keep working. Private channels the bot can't see are left alone.
It also creates the 📊┃dashboard channel (read-only for members, the bot can post) if it doesn't exist.

Dec 2026 reorganize:
- 🐸 CRYPTO section with 🎓┃graduates (meme radar's members channel, read-only). If the channel has no webhook yet, apply
  adds one and DMs the link to the owner to save in meme-radar as DISCORD_GRADUATES_WEBHOOK (the link is never logged).
- 🔒 LAB section at the bottom (private): every private text channel the bot can see that isn't in the layout above
  (practice tests, meme radar, system-status...) moves there, permissions kept, and '🪤-name' style names become
  '🪤┃name' to match the rest. The bot only sees private channels with Administrator: turn it on for the run.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = 'https://discord.com/api/v10'
UA = 'OddsAndEnds-layout'
MANAGE_CHANNELS = 1 << 4
SEND, VIEW, EMBED, HISTORY = 1 << 11, 1 << 10, 1 << 14, 1 << 16

# (category id or None to create, category name, [(channel id or 'NEW:name', channel name)]) in display order.
LAYOUT = [
    ('1575982243640250368', '━━ 📌 START HERE ━━', [
        ('1575717969584193627', '👋┃welcome'),
        ('1575720547289927740', '📜┃rules'),
        ('NEW:dashboard', '📊┃dashboard'),
        ('1464130009844158472', '📣┃updates'),
        ('1575908492089233638', '🗞️┃weekly-recap')]),
    ('1575139659816902777', '━━ 📈 KALSHI ━━', [
        ('1575139777232244736', '📈┃kalshi-picks'),
        ('1576456895546392707', '🐋┃whale-buys'),
        ('1575998099321655477', '📄┃paper-trades'),
        ('1575139867095077005', '🗓️┃daily-summary')]),
    ('1575988410437337108', '━━ 💼 SMART MONEY ━━', [
        ('1575883322318659664', '💼┃insider-buys'),
        ('1575903004924846141', '🏛️┃congress-trades')]),
    ('1575912951620046935', '━━ 🏈 SPORTS ━━', [
        ('1576112997120876635', '⏱️┃crunch-time'),
        ('1576591286654337075', '📺┃live-scores'),
        ('1575913165261119538', '🏆┃pick’em-contest')]),
    (None, '━━ 🎁 FREEBIES ━━', [
        ('1575707467101241384', '🎮┃free-games'),
        ('1575711604778205324', '🎰┃lottery-value')]),
    (None, '━━ 🐸 CRYPTO ━━', [
        ('NEW:graduates', '🎓┃graduates')]),
    ('1575721416286797855', '━━ 💬 COMMUNITY ━━', [
        ('1575721873210343495', '💬┃general-chat'),
        ('1575722248491245648', '🗣️┃pick-talk'),
        ('1575722330678894735', '🏅┃wins-and-losses'),
        ('1575722409837731900', '💡┃suggestions'),
        ('1575722496634781697', '🎲┃off-topic')]),
]
LAB = '━━ 🔒 LAB ━━'
TOPICS = {'NEW:dashboard': 'Live boards that update themselves every hour.',
          'NEW:graduates': '🎓 Coins that just left Pump.fun, checked for safety. Paper signals only: nothing here is financial advice.'}
GRAD_HOOK_NAME = 'Odds & Ends · Graduates'


def is_private(c, everyone_id):
    return any(o.get('id') == everyone_id and int(o.get('deny') or 0) & VIEW for o in c.get('permission_overwrites') or [])


def lab_name(name):
    """'🪤-resting-orders' -> '🪤┃resting-orders'; names already in house style (or with no emoji) stay as they are."""
    if '┃' in name or not name or name[0].isalnum():
        return name
    m = re.match(r'^([^a-zA-Z0-9-]+)-(.+)$', name)
    return '%s┃%s' % (m.group(1), m.group(2)) if m else name


def full_layout(guild_channels, everyone_id=None, layout=LAYOUT):
    """LAYOUT plus the 🔒 LAB section: private text channels the bot can see that LAYOUT doesn't place."""
    if not everyone_id:
        return list(layout)
    placed = {cid for _, _, chs in layout for cid, _ in chs}
    placed_names = {cid[4:] for _, _, chs in layout for cid, _ in chs if cid.startswith('NEW:')}
    cats = {c['id']: c for c in guild_channels if c.get('type') == 4}
    lab_cat = next((c['id'] for c in cats.values() if c['name'] == LAB), None)
    lab = []
    for c in sorted(guild_channels, key=lambda c: (cats.get(c.get('parent_id'), {}).get('position', 0), c.get('position', 0))):
        if c.get('type') != 0 or c['id'] in placed or any(n in c['name'] for n in placed_names):
            continue
        parent = cats.get(c.get('parent_id'))
        if is_private(c, everyone_id) or (parent and is_private(parent, everyone_id) and not c.get('permission_overwrites')):
            lab.append((c['id'], lab_name(c['name'])))
    return list(layout) + ([(lab_cat, LAB, lab)] if lab else [])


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
            existing = next((c for c in guild_channels if c.get('type') == 4 and c['name'] == cat_name), None)
            key = existing['id'] if existing else 'NEW:' + cat_name
            if not existing:
                steps.append(('create_category', cat_name))
        for ch_id, ch_name in chans:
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
    return steps


def describe(step):
    kind = step[0]
    if kind == 'rename':
        return 'rename   %s  →  %s' % (step[2], step[3])
    if kind == 'create_category':
        return 'new category  %s%s' % (step[1], '  (private: only you and the bot)' if step[1] == LAB else '')
    if kind == 'create_channel':
        return 'new channel  %s  (read-only for members)' % step[2]

    if kind == 'move':
        return 'move     %s  into its new section' % step[2]
    return 'skip     %s (channel %s not found; was it deleted?)' % (step[2], step[1])


def apply(api, gid, guild_channels, steps, bot_role_id, everyone_id, layout=None):
    layout = layout if layout is not None else full_layout(guild_channels, everyone_id)
    made = {}
    for s in steps:
        if s[0] == 'create_category':
            body = {'name': s[1], 'type': 4}
            if s[1] == LAB:   # private like the channels it holds: hidden from everyone, the bot keeps access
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
    # Order: categories top to bottom, channels inside each, moving any channel into its section (permissions kept).
    positions = []
    for i, (cat_id, cat_name, chans) in enumerate(layout):
        key = cat_id if cat_id and any(c['id'] == cat_id for c in guild_channels) else None
        if not key:
            key = made.get('NEW:' + cat_name) or next((c['id'] for c in guild_channels if c.get('type') == 4 and c['name'] == cat_name), None)
        if not key:
            continue
        positions.append({'id': key, 'position': i})
        for j, (ch_id, _) in enumerate(chans):
            real = made.get(ch_id, ch_id)
            if real.startswith('NEW:'):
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
    lay = full_layout(chans, gid)
    steps = plan(chans, lay)
    print('Plan (%d changes):' % len([s for s in steps if s[0] != 'missing']))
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
    made = apply(api, gid, chans, steps, bot_role, gid, lay) if steps else {}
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
