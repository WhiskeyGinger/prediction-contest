"""🗂️ One-time Odds & Ends channel layout: matching names, emoji prefixes, divider categories and a clean order.

Run "Server layout" (layout.yml) by hand. mode=plan (default) only prints what would change. mode=apply makes the
changes; it needs the bot to have **Manage Channels** (give it, run, then you can take it away again).
Channels are matched by ID, so it is safe to run twice: anything already right is skipped. Webhooks, onboarding,
roles and permissions are tied to channel IDs and keep working. Private channels the bot can't see are left alone.
It also creates the 📊┃dashboard channel (read-only for members, the bot can post) if it doesn't exist.
"""
import json
import os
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
    ('1575721416286797855', '━━ 💬 COMMUNITY ━━', [
        ('1575721873210343495', '💬┃general-chat'),
        ('1575722248491245648', '🗣️┃pick-talk'),
        ('1575722330678894735', '🏅┃wins-and-losses'),
        ('1575722409837731900', '💡┃suggestions'),
        ('1575722496634781697', '🎲┃off-topic')]),
]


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


def plan(guild_channels, layout=LAYOUT):
    """List of steps: ('rename', id, old, new) / ('create_category', name) / ('create_channel', key, name, cat_key) /
    ('move', id, name, cat_key). cat_key is a category id or 'NEW:<name>'. Positions are set at the end."""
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
        return 'new category  %s' % step[1]
    if kind == 'create_channel':
        return 'new channel  %s  (read-only for members; the bot posts the live dashboard here)' % step[2]
    if kind == 'move':
        return 'move     %s  into its new section' % step[2]
    return 'skip     %s (channel %s not found; was it deleted?)' % (step[2], step[1])


def apply(api, gid, guild_channels, steps, bot_role_id, everyone_id, layout=LAYOUT):
    made = {}
    for s in steps:
        if s[0] == 'create_category':
            c = api('POST', '/guilds/%s/channels' % gid, {'name': s[1], 'type': 4})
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
                                                          'topic': 'Live boards that update themselves every hour.'})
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


def main(env=os.environ, api=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    mode = (env.get('MODE') or 'plan').lower()
    if not token:
        print('DISCORD_BOT_TOKEN is missing.')
        return 1
    api = api or Discord(token)
    gid = api('GET', '/users/@me/guilds')[0]['id']
    chans = api('GET', '/guilds/%s/channels' % gid)
    steps = plan(chans)
    print('Plan (%d changes):' % len([s for s in steps if s[0] != 'missing']))
    for s in steps:
        print('  ' + describe(s))
    if not steps:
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
    apply(api, gid, chans, steps, bot_role, gid)
    print('\nDone. You can turn Manage Channels off again for the bot.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Anything above this line was already changed; run again to finish (it skips what is done).' % e)
        sys.exit(1)
