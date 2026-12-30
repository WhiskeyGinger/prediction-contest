"""🛠️ General server changes done by the bot (Server change workflow, run by hand or by Claude).

ACTION=whisk3y-layout   the owner-approved WHISK3Y server layout (whisk3y_layout.py): sections, moves, new channels, free/premium
                 permissions. Never deletes. ACTION=whisk3y-guides topics + pinned guides; ACTION=whisk3y-verify read-only
                 permission check for free, premium and bot access; ACTION=whisk3y-launch  join menu, default channels, server description; ACTION=whisk3y-finish the renames/topics that must wait
                 for the scanner update (live-calls -> proven-caller-alerts).
ACTION=delete    CHANNELS="weather-v2, weather-v3"   delete those text channels
ACTION=rename    CHANNELS="old-name"  NEW_NAME="🧪-new-name"   rename one channel
ACTION=topic     CHANNELS="name"  TEXT="..."   set a channel's topic
ACTION=invites  let members (@everyone) create invite links (needed for invite rewards).
ACTION=protect  set up Discord's AutoMod rules (protect.py): scams, spam, mention raids, slurs; alerts in #mod-log.
ACTION=join-option  CHANNELS="graduates"  NEW_NAME="🐸 Meme coin alerts"  ROLE="Meme Alerts"  TEXT="description"
                 add an option to the join menu (Onboarding question "What are you here for?"): picking it gives ROLE
                 and shows the channel. Skipped if an option already gives that role. Needs the bot's Manage Server.
ACTION=blueprint  WHISK3Y Master Blueprint V2 channel step (tracker items 003 and 063, approved 2026-12-13): renames and
                 moves the Performance Center and Community channels by ID (IDs, history and webhooks kept) and creates
                 #top-ranked-tokens, #rising-stars and #risk-alerts (members read-only) in PREMIUM INTELLIGENCE. Safe to rerun:
                 anything already right is skipped. No CHANNELS needed.
ACTION=pin       CHANNELS="speed-check"  NEW_NAME="title"  TEXT="message"   post a bot message (an embed) in one channel and
                 pin it. Rerun with the same title: the pinned message is edited in place instead of posting a new one.
                 TEXT may use \\n for new lines. Needs the bot's Send Messages + Pin Messages (or Manage Messages) there.
ACTION=access    CHANNELS="kalshi, kalshi-picks"  TEXT="read-only" (or "chat", or "hidden")   members' access to channels or sections
                 (a section is matched by its name without the ━━ and emoji, e.g. 'kalshi'): read-only = view, read history,
                 react, no typing; chat = view, read, type, attach, react and write in threads (tickets). Only the @everyone
                 overwrite changes; a channel with its own lock (deny View) inside a section stays private.
ACTION=description  TEXT="..."   set the server description (Discovery / invite card). Needs the bot's Manage Server.
ACTION=bot-access  CHANNELS="live intelligence"  let the bot itself post in those channels or sections (a section covers
                 its channels): View, Send, Embed Links, Attach Files, Read History, Manage Webhooks and Pin Messages, only the
                 ones the bot already has server-wide. For channels where members are read-only, so the bot was blocked too.
ACTION=app-only  CHANNELS="x-provider-phanes"  ROLE="bot ID"  an outside bot works in that one hidden channel (view, send, embed,
                 attach, history, manage webhooks there only) and cannot see any other. Add the bot without permissions first.
ACTION=app-shape  CHANNELS="x-provider-phanes"  ROLE="bot ID"  read only: how the last 10 posts are built (webhook, owner, embeds,
                 kinds of links). Never prints text, names or full links.
ACTION=move  CHANNELS="a, b"  NEW_NAME="SECTION"  move channels into a section; each keeps its own permissions.
ACTION=create  CHANNELS="premium-chat"  NEW_NAME="PREMIUM INTELLIGENCE"  TEXT="topic"   make one new text channel in a section,
                 with the same permissions as that section (copied), then let the bot post there. Stops if the name is taken.
ACTION=drop-join-option  ROLE="Major Spikes"  remove every join-menu option that gives ROLE (the role itself is kept).
ACTION=clean-old  CHANNELS="welcome, rules"  delete outdated posts (owner-approved 2026-12-22): in #welcome our bot's old
                 "Welcome to Odds & Ends" cards and the empty posts sent with them; in #rules the owner's old "📜 Server Rules"
                 post, only once a newer bot-pinned rules card exists there (the channel is never left without rules).
ACTION=delete-spam  CHANNELS="pick-talk, off-topic"  delete members' posts that ping @everyone or @here (ads like the
                 Nov 28 "Infinite Options" post). Never touches the owner's or any bot's posts. Plan first: it lists only the
                 channel and time of each post (no names or text: the logs are public). No CHANNELS = the 💬 chat channels.
ACTION=plain-names  take the emojis (and the ┃ ━━ ・ decoration around them) out of every channel and category name
                 (owner, 2026-12-18: emojis make it hard to see what a channel or section is). '🏆┃pick’em-contest' ->
                 'pick’em-contest', '━━ 📌 START HERE ━━' -> 'START HERE'. IDs, history, webhooks and permissions are kept;
                 a name that would be empty, or the same as another channel's in that section, is left alone. No CHANNELS.
mode=plan (default) prints what would change; mode=apply does it. Names are matched without their emoji prefix
('weather-v3' matches '🌡️-weather-v3'), and a name also matches a longer one that starts with it plus '-'
('weather-v2' matches '🌡️-weather-v2-the-old-weather-rules…'). A name that matches 0 or 2+ channels stops the run before
anything changes, and the core public channels (CORE) can never be deleted. Private channels need the bot to have
Administrator.
"""
import os
import re
import sys
import time

from health import find_section, norm_channel, plain_name
from layout import Discord

# Kalshi channels left CORE on 2026-12-20: the owner had them deleted (Kalshi on hold, focus on crypto).
CORE = {'welcome', 'rules', 'dashboard', 'updates', 'weekly-recap',
        'insider-buys', 'congress-trades', 'crunch-time', 'live-scores', 'pickem-contest', 'free-games',
        'lottery-value', 'graduates', 'rug-wallets', 'smart-money', 'proven-creators', 'general-chat', 'pick-talk', 'wins-and-losses', 'suggestions', 'off-topic', 'support', 'ask-barkeep', 'league', 'learn',
        'general', 'trade-discussion', 'daily-recap', 'weekly-performance', 'system-status', 'crypto-results',
        'top-ranked-tokens', 'rising-stars', 'risk-alerts', 'pump-calls', 'whisk3y-calls',
        'general-chat', 'announcements', 'how-to-use', 'notification-roles', 'dashboard-preview', 'dashboard', 'upgrade-to-premium', 'market-overview', 'trending-tokens',
        'premium-preview', 'dashboard-access', 'volume-spikes', 'breakouts', 'live-calls', 'proven-caller-alerts', 'ultimate-meme', 'wallet-confluence',
        'caller-leaderboard', 'premium-chat', 'shadow-research', 'bot-logs', 'scanner-health', 'meme-scanner', 'bundle-alerts'}
TEXT, VOICE, FORUM = 0, 2, 15


CATEGORY = 4


def matches(chans, key):
    if key.strip().isdigit():                          # a channel ID picks one of two same-named channels
        return [c for c in chans if c['id'] == key.strip()]
    key = norm_channel(key)
    exact = [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']) == key]
    if not exact:                                       # a section by name (delete only; see plan())
        exact = [c for c in chans if c.get('type') == CATEGORY and norm_channel(c['name']) == key]
    return exact or [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']).startswith(key + '-')]


def plan(chans, action, names, new_name='', text=''):
    """[(verb, channel, detail)] or raise ValueError with a plain reason."""
    if action not in ('delete', 'rename', 'topic', 'join-option', 'pin', 'move'):
        raise ValueError('unknown action %r (use delete, rename, topic, join-option, pin or move)' % action)
    if not names:
        raise ValueError('no channel names given')
    if action in ('rename', 'topic', 'join-option', 'pin') and len(names) != 1:
        raise ValueError('%s takes exactly one channel' % action)
    if action in ('rename', 'join-option', 'move') and not new_name:
        raise ValueError('%s needs NEW_NAME' % action)
    steps = []
    for n in names:
        m = matches(chans, n)
        if not m:
            raise ValueError('no channel matches %r' % n)
        if len(m) > 1:
            secs = {c['id']: c['name'] for c in chans if c.get('type') == 4}
            raise ValueError('%r matches %d channels (%s); use the channel ID' % (
                n, len(m), ', '.join('%s in %s, ID %s' % (c['name'], secs.get(c.get('parent_id'), 'no section'), c['id']) for c in m)))
        c = m[0]
        if c.get('type') == CATEGORY:
            if action != 'delete':
                raise ValueError('%r is a section; only delete works on sections here' % n)
            left = [x['name'] for x in chans if x.get('parent_id') == c['id'] and not any(
                (m := matches(chans, other)) and len(m) == 1 and m[0]['id'] == x['id'] for other in names)]
            if left:
                raise ValueError('section %s still has channels not being deleted: %s' % (c['name'], ', '.join(left)))
        if action == 'delete' and norm_channel(c['name']) in CORE:
            raise ValueError('#%s is a core channel and is never deleted by this workflow' % c['name'])
        steps.append((action, c, new_name if action in ('rename', 'join-option', 'move') else text))
    return steps


# ── WHISK3Y Master Blueprint V2: Performance Center + Community names, and the three V2 channels ──────────────────
# Matched by channel ID (from the 2026-12-13 server snapshot), so a name already changed is simply skipped.
SEND_BIT, VIEW_BIT, HISTORY_BIT = 1 << 11, 1 << 10, 1 << 16
CAT_PREMIUM, CAT_PERFORMANCE, CAT_COMMUNITY, CAT_CRYPTO = (
    '1581329042290901142', '1581329296096497788', '1575721416286797855', '1578507685068931254')
# (channel id, new name or None to keep, new category id or None to keep, make members read-only?)
BLUEPRINT_MOVES = [
    ('1581331567156924518', 'weekly-performance', None, False),           # was #kalshi-performance
    ('1581331570860761261', 'system-status', None, False),                # was #scanner-status (public feed health)
    ('1581334075837517985', 'daily-recap', CAT_PERFORMANCE, True),       # was #kalshi-discussion (never posted)
    ('1575721873210343495', 'general', None, False),                     # was #general-chat (no emoji since 2026-12-18)
    ('1581334073018683414', 'trade-discussion', None, False),            # was #crypto-discussion
    ('1579639445295075349', None, CAT_COMMUNITY, False),                 # 🎫┃support joins COMMUNITY
    ('1580587849584222308', None, CAT_CRYPTO, False),                    # #pump-calls (bot feed) leaves COMMUNITY
]
BLUEPRINT_NEW = [  # (name, category, topic)
    ('top-ranked-tokens', CAT_PREMIUM, 'Top 10 eligible S+/S/A tokens by Universal Alpha Score, one message edited in place. Research only, not financial advice.'),
    ('rising-stars', CAT_PREMIUM, 'Tokens up 8+ points in five minutes, A tier or better, all gates passed. Research only, not financial advice.'),
    ('risk-alerts', CAT_PREMIUM, 'Downgrades, insider selling, stale data and invalidations, linked to the original alert.'),
]


def blueprint_plan(chans, gid):
    """[(verb, channel id or None, detail dict, line)] — what still needs doing. Pure: easy to test."""
    by_id = {c['id']: c for c in chans}
    steps = []
    for cid, name, cat, read_only in BLUEPRINT_MOVES:
        c = by_id.get(cid)
        if not c:
            raise ValueError('channel %s from the blueprint list is missing; run a server snapshot first' % cid)
        patch = {}
        if name and c['name'] != name:
            patch['name'] = name
        if cat and c.get('parent_id') != cat:
            patch['parent_id'] = cat
        if patch:
            steps.append(('patch', cid, patch, '#%s: %s' % (c['name'], ', '.join(
                ('rename to #%s' % v) if k == 'name' else 'move to %s' % by_id.get(v, {}).get('name', v) for k, v in patch.items()))))
        if read_only:
            ow = next((o for o in c.get('permission_overwrites') or [] if o['id'] == gid), None)
            if not ow or not int(ow.get('deny', 0)) & SEND_BIT:
                allow = (int(ow['allow']) if ow else 0) & ~SEND_BIT
                deny = (int(ow['deny']) if ow else 0) | SEND_BIT
                steps.append(('readonly', cid, {'type': 0, 'allow': str(allow), 'deny': str(deny)}, '#%s: members read-only' % (name or c['name'])))
    names = {norm_channel(c['name']) for c in chans}
    for name, cat, topic in BLUEPRINT_NEW:
        if name not in names:
            steps.append(('create', None, {'name': name, 'type': 0, 'parent_id': cat, 'topic': topic,
                                           'permission_overwrites': [{'id': gid, 'type': 0, 'allow': str(VIEW_BIT | HISTORY_BIT), 'deny': str(SEND_BIT)}]},
                          'create #%s in %s (members read-only)' % (name, by_id.get(cat, {}).get('name', cat))))
    return steps


def blueprint(api, gid, chans, mode):
    try:
        steps = blueprint_plan(chans, gid)
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    print('Plan:' if steps else 'Nothing to change: the blueprint channel step is already done.')
    for _, _, _, line in steps:
        print('  ' + line)
    if not steps:
        return 0
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for verb, cid, body, line in steps:
        if verb == 'patch':
            api('PATCH', '/channels/%s' % cid, body)
        elif verb == 'readonly':
            api('PUT', '/channels/%s/permissions/%s' % (cid, gid), body)
        else:
            try:
                api('POST', '/guilds/%s/channels' % gid, body)
            except RuntimeError as e:
                if 'Discord 403' not in str(e):
                    raise
                plain = {k: v for k, v in body.items() if k != 'permission_overwrites'}
                api('POST', '/guilds/%s/channels' % gid, plain)
                line += ' (created WITHOUT the read-only setting: the bot lacks Manage Permissions)'
        print('Done: ' + line)
    return 0


def role_key(name):
    return re.sub(r'[^a-z0-9]', '', str(name or '').lower())


def split_emoji(title):
    """'🐸 Meme coin alerts' -> ('🐸', 'Meme coin alerts')."""
    head, _, rest = title.strip().partition(' ')
    return (head, rest.strip()) if rest and not re.search(r'[A-Za-z0-9]', head) else (None, title.strip())


def hidden_from_everyone(c, chans, gid):
    """True when @everyone can't see channel c (its own rule, else its section's)."""
    return c['id'] not in public_defaults(chans, gid, [c['id']])[0]


def public_defaults(chans, gid, ids):
    """(ids @everyone can still see, names of the ones it can't). A channel's own @everyone overwrite wins; else its section's."""
    by = {c['id']: c for c in chans}

    def hidden(c):
        ow = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == gid), None)
        if ow:
            return bool(int(ow.get('deny', 0)) & VIEW_BIT) and not int(ow.get('allow', 0)) & VIEW_BIT
        p = by.get(c.get('parent_id'))
        return bool(p) and hidden(p)
    keep = [i for i in ids if i in by and not hidden(by[i])]
    return keep, [by[i]['name'] if i in by else i for i in ids if i not in keep]


def drop_join_option(onboarding, roles, role_name):
    """(new onboarding body for PUT, message) or (None, why nothing changes). Pure."""
    role = next((r for r in roles if role_key(r['name']) == role_key(role_name)), None)
    if not role:
        return None, 'no role named %r' % role_name
    prompts = onboarding.get('prompts') or []
    gone = [o.get('title') for p in prompts for o in p.get('options') or [] if role['id'] in (o.get('role_ids') or [])]
    if not gone:
        return None, 'no join-menu option gives %s' % role['name']

    def put_option(o):
        e = o.get('emoji') or {}
        out = {k: o.get(k) for k in ('id', 'title', 'description', 'role_ids', 'channel_ids')}
        out.update(emoji_id=e.get('id'), emoji_name=e.get('name'), emoji_animated=bool(e.get('animated')))
        return out
    body = {'prompts': [], 'default_channel_ids': onboarding.get('default_channel_ids') or [],
            'enabled': onboarding.get('enabled', True), 'mode': onboarding.get('mode', 0)}
    for p in prompts:
        q = {k: p.get(k) for k in ('id', 'type', 'title', 'single_select', 'required', 'in_onboarding')}
        q['options'] = [put_option(o) for o in p.get('options') or [] if role['id'] not in (o.get('role_ids') or [])]
        body['prompts'].append(q)
    return body, 'remove %s from the join menu (role %s kept)' % (', '.join('"%s"' % t for t in gone), role['name'])


def join_option(onboarding, roles, channel, title, role_name, description='', prompt_title='What are you here for?', now=time.time):
    """(new onboarding body for PUT, message) or (None, why it's skipped/stopped). Pure: easy to test."""
    role = next((r for r in roles if role_key(r['name']) == role_key(role_name)), None)
    if not role:
        return None, 'no role named %r' % role_name
    prompts = onboarding.get('prompts') or []
    prompt = next((p for p in prompts if role_key(p.get('title')) == role_key(prompt_title)), None)
    if not prompt:
        return None, 'no join-menu question %r' % prompt_title
    if any(role['id'] in (o.get('role_ids') or []) for o in prompt.get('options') or []):
        return None, 'the join menu already has an option for %s' % role['name']

    def put_option(o):
        e = o.get('emoji') or {}
        out = {k: o.get(k) for k in ('id', 'title', 'description', 'role_ids', 'channel_ids')}
        out.update(emoji_id=e.get('id'), emoji_name=e.get('name'), emoji_animated=bool(e.get('animated')))
        return out
    emoji, text = split_emoji(title)
    new = {'id': str((int(now() * 1000) - 1420070400000) << 22), 'title': text, 'description': description or None,
           'role_ids': [role['id']], 'channel_ids': [channel['id']], 'emoji_id': None, 'emoji_name': emoji, 'emoji_animated': False}
    body = {'prompts': [], 'default_channel_ids': onboarding.get('default_channel_ids') or [],
            'enabled': onboarding.get('enabled', True), 'mode': onboarding.get('mode', 0)}
    for p in prompts:
        q = {k: p.get(k) for k in ('id', 'type', 'title', 'single_select', 'required', 'in_onboarding')}
        q['options'] = [put_option(o) for o in p.get('options') or []] + ([new] if p is prompt else [])
        body['prompts'].append(q)
    return body, 'add "%s" to "%s": gives %s, shows #%s' % (title, prompt['title'], role['name'], channel['name'])


def pin_body(title, text, color=0x3B82F6):
    return {'embeds': [{'title': title, 'description': text.replace('\\n', '\n')[:4000], 'color': color}],
            'allowed_mentions': {'parse': []}}


def pin(api, c, title, text, mode):
    """Post TEXT under TITLE in channel c and pin it; if the bot already pinned a message with that title, edit it."""
    if not title or not text.strip():
        print('Stopped: pin needs a title (new_name) and the message (text). Nothing was changed.')
        return 1
    me = api('GET', '/users/@me')
    pins = api('GET', '/channels/%s/pins' % c['id']) or []
    old = next((m for m in pins if m.get('author', {}).get('id') == me['id']
                and any(e.get('title') == title for e in m.get('embeds') or [])), None)
    print('Plan:\n  %s pinned message "%s" in #%s' % ('update the' if old else 'post and pin a', title, c['name']))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    if old:
        api('PATCH', '/channels/%s/messages/%s' % (c['id'], old['id']), pin_body(title, text))
        print('Done: updated the pinned message in #%s' % c['name'])
        return 0
    msg = api('POST', '/channels/%s/messages' % c['id'], pin_body(title, text))
    api('PUT', '/channels/%s/pins/%s' % (c['id'], msg['id']))
    print('Done: posted and pinned in #%s' % c['name'])
    return 0


# ── members' access and the server description ─────────────────────────────────────────────────────────────────────
ACCESS = {  # allow, deny for @everyone
    'read-only': ((1 << 10) | (1 << 16) | (1 << 6), 1 << 11),
    'chat': ((1 << 10) | (1 << 16) | (1 << 6) | (1 << 11) | (1 << 14) | (1 << 15) | (1 << 38), 1 << 17),
    'hidden': (0, 1 << 10),   # members can't see it at all; history kept (2026-12-20: Kalshi on hold)
}


def access_plan(chans, gid, names, level):
    """[(channel, new overwrites)] giving @everyone the ACCESS level on each named text channel or section."""
    if level not in ACCESS:
        raise ValueError('text must be one of: %s' % ', '.join(ACCESS))
    if not names:
        raise ValueError('name at least one channel or section')
    allow, deny = ACCESS[level]
    out = []
    for n in names:
        key = norm_channel(n)
        found = [c for c in chans if c.get('type') in (0, 4) and norm_channel(c['name']) == key]
        if len(found) != 1:
            raise ValueError('"%s" matches %d channels or sections' % (n, len(found)))
        c = found[0]
        ow = [o for o in c.get('permission_overwrites') or [] if o.get('id') != gid]
        cur = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == gid), None)
        if cur and int(cur.get('allow', 0)) == allow and int(cur.get('deny', 0)) == deny:
            continue
        out.append((c, [{'id': gid, 'type': 0, 'allow': str(allow), 'deny': str(deny)}] + ow))
    return out


def onboarding_without(onboarding, ids):
    """(new onboarding body for PUT, names-free message) with the channel ids taken out of the join menu, or (None, why).
    Discord refuses to hide a channel that is still a join-menu channel ("Onboarding channels must be readable by everyone").
    Options left with no channels and no roles are dropped. Pure."""
    ids = set(ids)
    defaults = onboarding.get('default_channel_ids') or []
    in_options = [o for p in onboarding.get('prompts') or [] for o in p.get('options') or [] if ids & set(o.get('channel_ids') or [])]
    if not ids & set(defaults) and not in_options:
        return None, 'not in the join menu'

    def put_option(o):
        e = o.get('emoji') or {}
        out = {k: o.get(k) for k in ('id', 'title', 'description', 'role_ids')}
        out['channel_ids'] = [i for i in o.get('channel_ids') or [] if i not in ids]
        out.update(emoji_id=e.get('id'), emoji_name=e.get('name'), emoji_animated=bool(e.get('animated')))
        return out
    body = {'prompts': [], 'default_channel_ids': [i for i in defaults if i not in ids],
            'enabled': onboarding.get('enabled', True), 'mode': onboarding.get('mode', 0)}
    for p in onboarding.get('prompts') or []:
        q = {k: p.get(k) for k in ('id', 'type', 'title', 'single_select', 'required', 'in_onboarding')}
        q['options'] = [x for x in (put_option(o) for o in p.get('options') or []) if x['channel_ids'] or x['role_ids']]
        body['prompts'].append(q)
    return body, 'take it out of the join menu first (%d default channel%s, %d option%s)' % (
        len(defaults) - len(body['default_channel_ids']), '' if len(defaults) - len(body['default_channel_ids']) == 1 else 's',
        len(in_options), '' if len(in_options) == 1 else 's')


def access(api, gid, chans, names, level, mode):
    try:
        steps = access_plan(chans, gid, names, (level or '').strip().lower())
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    print('Plan:' if steps else 'Nothing to change: members already have that access.')
    for c, _ in steps:
        print('  members get %s access to %s%s' % (level, '' if c.get('type') == 4 else '#', c['name']))
    if not steps or mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.' if steps else '')
        return 0
    if level == 'hidden':   # a join-menu channel can't be hidden until it's out of the join menu
        board = api('GET', '/guilds/%s/onboarding' % gid)
        body, msg = onboarding_without(board, [c['id'] for c, _ in steps if c.get('type') != 4])
        if body is not None:
            api('PUT', '/guilds/%s/onboarding' % gid, body)
            print('Done: %s' % msg.replace('take it out of the join menu first', 'took them out of the join menu'))
    for c, ow in steps:
        api('PATCH', '/channels/%s' % c['id'], {'permission_overwrites': ow})
        print('Done: %s is now %s for members' % (c['name'], level))
    return 0


def description(api, gid, text, mode):
    text = (text or '').strip()
    if not text or len(text) > 120:
        print('Stopped: the description must be 1–120 characters (Discord\'s limit); this one is %d. Nothing was changed.' % len(text))
        return 1
    old = api('GET', '/guilds/%s' % gid).get('description') or ''
    if old == text:
        print('Nothing to change: the description is already that.')
        return 0
    print('Plan:\n  server description: "%s"\n                 → "%s"' % (old, text))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    api('PATCH', '/guilds/%s' % gid, {'description': text})
    print('Done: server description updated.')
    return 0


# ── The bot's own access (2026-12-18: #breaking-news and #narrative-alerts got 403: members' read-only rule blocked the bot) ─
BOT_WANT = (1 << 10) | (1 << 11) | (1 << 14) | (1 << 15) | (1 << 16) | (1 << 29) | (1 << 51)
ADMIN_BIT = 1 << 3


def bot_server_perms(api, gid, bot_id):
    """The bot's server-wide permissions (@everyone plus its roles); every bit when it has Administrator."""
    roles = {r['id']: int(r.get('permissions', 0)) for r in api('GET', '/guilds/%s/roles' % gid)}
    have = roles.get(gid, 0)
    for rid in api('GET', '/guilds/%s/members/%s' % (gid, bot_id)).get('roles') or []:
        have |= roles.get(rid, 0)
    return (1 << 53) - 1 if have & ADMIN_BIT else have


def create_plan(chans, names, section, topic=''):
    """(body, line) for one new text channel, or raise ValueError. Pure: easy to test."""
    if len(names) != 1:
        raise ValueError('create takes exactly one channel name')
    name = re.sub(r'[^a-z0-9-]+', '-', names[0].strip().lower()).strip('-')
    if not name:
        raise ValueError('the channel name is empty')
    if matches(chans, name) and any(norm_channel(c['name']) == name for c in matches(chans, name)):
        raise ValueError('#%s already exists' % name)
    sec = find_section(chans, section)
    if not sec:
        raise ValueError('no section named %r' % section)
    body = {'name': name, 'type': TEXT, 'parent_id': sec['id'], 'permission_overwrites': sec.get('permission_overwrites') or []}
    if topic:
        body['topic'] = topic[:1024]
    return body, 'make #%s in %s (same permissions as the section%s)' % (name, sec['name'], '; topic set' if topic else '')


def create(api, gid, chans, names, section, topic, mode):
    try:
        body, line = create_plan(chans, names, section, topic)
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    print('Plan:\n  %s\n  then let the bot post there' % line)
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    made = api('POST', '/guilds/%s/channels' % gid, body)
    print('Done: made #%s (ID %s)' % (made.get('name'), made.get('id')))
    return bot_access(api, gid, api('GET', '/guilds/%s/channels' % gid), [made.get('id') or body['name']], mode)


def bot_access_plan(chans, names, bot_id, have):
    """[(channel, new overwrites)] adding the bot's own allow on each named channel (a section: it and its channels)."""
    if not names:
        raise ValueError('name at least one channel or section')
    want = BOT_WANT & have
    targets = []
    for n in names:
        key = norm_channel(n)
        found = [c for c in chans if c.get('type') in (0, 4, 5, 15) and str(c.get('id')) == str(n)]  # a just-made channel
        found = found or [c for c in chans if c.get('type') in (0, 4, 5, 15) and norm_channel(c['name']) == key]
        if len(found) != 1:
            raise ValueError('"%s" matches %d channels or sections' % (n, len(found)))
        targets.append(found[0])
        if found[0].get('type') == 4:
            targets += [c for c in chans if c.get('parent_id') == found[0]['id'] and c.get('type') in (0, 5, 15)]
    out, done = [], set()
    for c in targets:
        if c['id'] in done:
            continue
        done.add(c['id'])
        ows = c.get('permission_overwrites') or []
        cur = next((o for o in ows if o.get('id') == bot_id), None)
        allow, deny = (int(cur['allow']), int(cur['deny'])) if cur else (0, 0)
        new_allow, new_deny = allow | want, deny & ~want
        if (new_allow, new_deny) == (allow, deny):
            continue
        out.append((c, [o for o in ows if o.get('id') != bot_id] +
                    [{'id': bot_id, 'type': 1, 'allow': str(new_allow), 'deny': str(new_deny)}]))
    return out


def house_bots(api, gid, me):
    """{bot id: name} for every bot that made one of the server's own house-style webhooks ('Odds & Ends · …' or
    'WHISK3Y …'), plus this bot. The Cloudflare workers post with their own bot token, which can be a different bot."""
    bots = {me['id']: me.get('username') or 'this bot'}
    try:
        hooks = api('GET', '/guilds/%s/webhooks' % gid) or []
    except RuntimeError:
        hooks = []
    try:   # every bot has its own managed role: tags.bot_id. House bots are named Whisk3y / Odds & Ends.
        for r in api('GET', '/guilds/%s/roles' % gid) or []:
            bid = (r.get('tags') or {}).get('bot_id')
            if bid:
                print('  bot role: %s' % r.get('name'))
                if re.search(r'intelligence', r.get('name') or '', re.I):   # the Cloudflare workers' bot
                    bots.setdefault(bid, r.get('name'))
    except RuntimeError:
        pass
    for h in hooks:
        u, name = h.get('user') or {}, (h.get('name') or '')
        if u.get('bot') and u.get('id') and (name.startswith('Odds & Ends') or name.upper().startswith('WHISK3Y')):
            bots.setdefault(u['id'], u.get('username') or u['id'])
    return bots


def bot_access(api, gid, chans, names, mode):
    me = api('GET', '/users/@me')
    bots = house_bots(api, gid, me)
    print('Bots: %s' % ', '.join(sorted(bots.values())))
    have = bot_server_perms(api, gid, me['id'])
    missing = [n for b, n in ((1 << 29, 'Manage Webhooks'), (1 << 51, 'Pin Messages'), (1 << 11, 'Send Messages')) if not have & b]
    try:
        steps = []
        for bid in bots:   # each bot gets only what this bot itself may grant
            done = {c['id']: ow for c, ow in steps}
            view = [dict(c, permission_overwrites=done.get(c['id'], c.get('permission_overwrites'))) for c in chans]
            for c, ow in bot_access_plan(view, names, bid, have):
                steps = [(x, o) for x, o in steps if x['id'] != c['id']] + [(c, ow)]
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    if missing:
        print('Note: the bot lacks %s server-wide, so it cannot be given that here.' % ', '.join(missing))
    print('Plan:' if steps else 'Nothing to change: the bot can already post there.')
    for c, _ in steps:
        print('  bot can post in %s%s' % ('' if c.get('type') == 4 else '#', c['name']))
    if not steps or mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.' if steps else '')
        return 0
    failed = 0
    for c, ow in steps:
        try:
            api('PATCH', '/channels/%s' % c['id'], {'permission_overwrites': ow})
            print('Done: %s' % c['name'])
        except RuntimeError as e:
            failed += 1
            print('Could not change %s: %s' % (c['name'], str(e)[:120]))
    return 1 if failed else 0


# ── No emojis in names (owner, 2026-12-18) ─────────────────────────────────────────────────────────────────────────────
KINDS = {0: 'text', 2: 'voice', 4: 'category', 5: 'announcement', 13: 'stage', 15: 'forum', 16: 'media'}


def plain_names_plan(chans):
    """([(id, old, new, kind)], [(name, reason)]): every channel/category whose name has emojis, categories first."""
    steps, skipped = [], []
    rows = sorted((c for c in chans if c.get('type') in KINDS), key=lambda c: (c.get('type') != 4, c.get('position', 0)))
    final = {c['id']: c['name'] for c in rows}
    for c in rows:
        kind = c['type']
        new = plain_name(c['name'], 0 if kind in (0, 5, 15, 16) else kind)
        if new == c['name']:
            continue
        if not new:
            skipped.append((c['name'], 'nothing left without the emojis'))
            continue
        twin = next((x for x in rows if x['id'] != c['id'] and x.get('type') == kind and x.get('parent_id') == c.get('parent_id')
                     and final[x['id']].lower() == new.lower()), None)
        if twin:
            skipped.append((c['name'], 'would have the same name as %s in that section' % final[twin['id']]))
            continue
        final[c['id']] = new
        steps.append((c['id'], c['name'], new, KINDS[kind]))
    return steps, skipped


def plain_names(api, chans, mode, sleep=time.sleep):
    steps, skipped = plain_names_plan(chans)
    print('Plan:' if steps else 'Nothing to rename: no channel or category name has an emoji.')
    for _, old, new, kind in steps:
        print('  %-12s %s  ->  %s' % (kind, old, new))
    for name, why in skipped:
        print('  left alone   %s (%s)' % (name, why))
    if not steps:
        return 0
    if mode != 'apply':
        print('\n%d to rename. Plan only. Run again with mode = apply to do it.' % len(steps))
        return 0
    failed = []
    for cid, old, new, kind in steps:
        try:
            api('PATCH', '/channels/%s' % cid, {'name': new})
            print('Done: %s -> %s' % (old, new))
        except RuntimeError as e:
            failed.append(old)
            print('Could not rename %s: %s' % (old, str(e)[:120]))
        sleep(0.6)
    print('\n%d renamed, %d failed.' % (len(steps) - len(failed), len(failed)))
    return 1 if failed else 0


# ── 🧹 outdated posts in START HERE (owner-approved 2026-12-22) ───────────────────────────────────────────────────────
OLD_WELCOME = 'Welcome to Odds & Ends'
RULES_TITLE = '📜 Server Rules'


def _ts(m):
    import datetime as _dt
    return _dt.datetime.fromisoformat(m['timestamp'].replace('Z', '+00:00')).timestamp()


def old_posts(channel_name, msgs, me, owner):
    """The messages clean-old deletes from one channel (pure: easy to test)."""
    name = norm_channel(channel_name)
    if name == 'welcome':
        cards = [m for m in msgs if (m.get('author') or {}).get('id') == me
                 and any(OLD_WELCOME in (e.get('title') or '') for e in m.get('embeds') or [])]
        near = [m for m in msgs if (m.get('author') or {}).get('id') == me and m not in cards
                and not (m.get('content') or '').strip() and not m.get('embeds')
                and any(abs(_ts(m) - _ts(c)) <= 120 for c in cards)]
        return cards + near
    if name == 'rules':
        new = [m for m in msgs if (m.get('author') or {}).get('id') == me and m.get('pinned')
               and any((e.get('title') or '') == RULES_TITLE for e in m.get('embeds') or [])]
        if not new:
            return []
        newest = max(_ts(m) for m in new)
        return [m for m in msgs if (m.get('author') or {}).get('id') == owner
                and (m.get('content') or '').lstrip().startswith('# ' + RULES_TITLE) and _ts(m) < newest]
    raise ValueError('clean-old works on #welcome and #rules only')


SPAM_CHANNELS = ['general-chat', 'pick-talk', 'wins-and-losses', 'off-topic', 'trade-discussion', 'suggestions']


def spam_posts(msgs, me, owner):
    """Members' posts that ping @everyone/@here (pure: easy to test). Bots, our bot and the owner are never touched."""
    out = []
    for m in msgs:
        a = m.get('author') or {}
        if a.get('bot') or a.get('id') in (me, owner) or m.get('webhook_id'):
            continue
        text = m.get('content') or ''
        if m.get('mention_everyone') or '@everyone' in text or '@here' in text:
            out.append(m)
    return out


def delete_spam(api, gid, chans, names, mode):
    me = api('GET', '/users/@me')['id']
    owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    todo = []
    for n in names or SPAM_CHANNELS:
        m = matches(chans, n)
        if len(m) != 1:
            print('  skip #%s: no single channel with that name' % n)
            continue
        c = m[0]
        msgs = api('GET', '/channels/%s/messages?limit=100' % c['id']) or []
        todo += [(c, x) for x in spam_posts(msgs, me, owner)]
    print('Plan:')
    for c, x in todo:
        print('  delete in #%s: a member post pinging @everyone/@here (%s)' % (c['name'], x['timestamp'][:16]))
    if not todo:
        print('  nothing to delete')
        return 0
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for c, x in todo:
        api('DELETE', '/channels/%s/messages/%s' % (c['id'], x['id']))
    print('Done: deleted %d spam post(s).' % len(todo))
    return 0


def clean_old(api, gid, chans, names, mode):
    me = api('GET', '/users/@me')['id']
    owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    todo = []
    try:
        for n in names or ['welcome', 'rules']:
            m = matches(chans, n)
            if len(m) != 1:
                raise ValueError('no single channel matches %r' % n)
            c = m[0]
            msgs = api('GET', '/channels/%s/messages?limit=50' % c['id']) or []
            todo += [(c, x) for x in old_posts(c['name'], msgs, me, owner)]
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    print('Plan:')
    for c, x in todo:
        what = ((x.get('embeds') or [{}])[0].get('title') or (x.get('content') or '').strip().split('\n')[0] or 'empty post')
        print('  delete in #%s: %s (%s)' % (c['name'], what[:60], x['timestamp'][:16]))
    if not todo:
        print('  nothing to delete')
        return 0
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for c, x in todo:
        api('DELETE', '/channels/%s/messages/%s' % (c['id'], x['id']))
    print('Done: deleted %d old post(s).' % len(todo))
    return 0


APP_WANT = (1 << 10) | (1 << 11) | (1 << 14) | (1 << 15) | (1 << 16) | (1 << 29)   # view, send, embed, attach, history, manage webhooks


def app_only_plan(chans, gid, names, app):
    """[(channel, allow, deny, line)]: one outside bot works in one channel and sees nothing else. Pure.
    Only channels and sections that everyone can see need a lock; a hidden one is closed to the bot already."""
    if len(names) != 1:
        raise ValueError('app-only takes exactly one channel')
    if not re.fullmatch(r'\d{17,20}', app or ''):
        raise ValueError("ROLE must be the bot's ID")
    found = [c for c in chans if c.get('type') == TEXT and norm_channel(c['name']) == norm_channel(names[0])]
    if len(found) != 1:
        raise ValueError('"%s" matches %d channels' % (names[0], len(found)))
    home, view, out = found[0], 1 << 10, []
    everyone = next((o for o in home.get('permission_overwrites') or [] if o.get('id') == gid), None)
    if not everyone or not int(everyone.get('deny', 0)) & view:
        raise ValueError('#%s is not hidden from members' % home['name'])

    def mine(c):
        o = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == app), None)
        return (int(o['allow']), int(o['deny'])) if o else None
    if mine(home) != (APP_WANT, 0):
        out.append((home, APP_WANT, 0, 'works in #%s' % home['name']))
    for c in chans:
        if c['id'] == home['id'] or mine(c) == (0, view):
            continue
        ev = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == gid), None)
        if mine(c) is None and ev and int(ev.get('deny', 0)) & view:
            continue
        out.append((c, 0, view, 'cannot see %s%s' % ('' if c.get('type') == CATEGORY else '#', c['name'])))
    return out


def app_only(api, gid, chans, names, app, mode):
    try:
        steps = app_only_plan(chans, gid, names, app)
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    try:
        m = api('GET', '/guilds/%s/members/%s' % (gid, app))
    except RuntimeError:
        m = None
    if m and not (m.get('user') or {}).get('bot'):
        print('Stopped: that ID is not a bot. Nothing was changed.')
        return 1
    if m:
        perms = 0
        for r in api('GET', '/guilds/%s/roles' % gid):
            if r['id'] in (m.get('roles') or []):
                perms |= int(r['permissions'])
        print('Bot: %s, server-wide permissions of its own: %s' % (m['user'].get('username'), perms or 'none'))
        if perms & (1 << 3):
            print('Stopped: it has Administrator, so a channel lock would do nothing. Remove it and add it again without permissions.')
            return 1
    else:
        print('The bot is not in the server yet.')
    print('Plan:' if steps else 'Nothing to change: it is already locked to that channel.')
    for _, _, _, line in steps:
        print('  ' + line)
    if not steps or mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.' if steps else '')
        return 0
    if not m:
        print('Stopped: add the bot first. Nothing was changed.')
        return 1
    failed = 0
    for c, allow, deny, line in sorted(steps, key=lambda s: s[1] != 0):      # the locks first, its own channel last
        try:
            api('PUT', '/channels/%s/permissions/%s' % (c['id'], app), {'type': 1, 'allow': str(allow), 'deny': str(deny)})
        except RuntimeError as e:
            failed += 1
            print('  FAILED %s: %s' % (line, str(e)[:120]))
    print('Done: %d of %d.' % (len(steps) - failed, len(steps)))
    return 1 if failed else 0


def message_shape(m, app):
    """How one message is built, without any of its text or full links (the logs are public). Pure."""
    where = {'content': [m.get('content')], 'embeds': [], 'components': []}
    for e in m.get('embeds') or []:
        where['embeds'] += [e.get('url'), e.get('title'), e.get('description'), (e.get('author') or {}).get('url')] + [x.get('value') for x in e.get('fields') or []]

    def walk(items):
        for c in items or []:
            where['components'] += [c.get('content'), c.get('url')]
            walk(c.get('components'))
            walk([c['accessory']] if c.get('accessory') else [])
    walk(m.get('components'))
    posts, links = set(), []
    for k, parts in where.items():
        for raw in parts:
            for host, path in re.findall(r'https://([^/\s<>()\[\]]+)(/[^\s<>()\[\]]*)?', str(raw or '')):
                hit = re.match(r'/[A-Za-z0-9_]{1,15}/status/(\d{17,20})', path or '')
                if hit:
                    posts.add(hit.group(1))
                links.append('%s: %s%s' % (k, host, '/<name>/status/<id>' if hit else ' (other)'))
    a = m.get('author') or {}
    return {'bot': bool(a.get('bot')), 'author is the app': a.get('id') == app, 'webhook': bool(m.get('webhook_id')),
            'app owns it': m.get('application_id') == app, 'edited': bool(m.get('edited_timestamp')), 'type': m.get('type'),
            'embeds': len(m.get('embeds') or []), 'embed parts': sorted({k for e in m.get('embeds') or [] for k in e}),
            'components': len(m.get('components') or []), 'different posts': len(posts), 'links': sorted(set(links))}


def app_shape(api, chans, names, app):
    found = [c for c in chans if c.get('type') == TEXT and len(names) == 1 and norm_channel(c['name']) == norm_channel(names[0])]
    if len(found) != 1:
        print('Stopped: name exactly one channel.')
        return 1
    msgs = api('GET', '/channels/%s/messages?limit=10' % found[0]['id'])
    print('%d messages in #%s' % (len(msgs), found[0]['name']))
    for m in msgs:
        print('  %s %s' % (m['timestamp'][:19], message_shape(m, app)))
    return 0


def main(env=os.environ, api=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    mode = (env.get('MODE') or 'plan').lower()
    action = (env.get('ACTION') or '').strip().lower()
    names = [n.strip() for n in (env.get('CHANNELS') or '').split(',') if n.strip()]
    if not token:
        print('DISCORD_BOT_TOKEN is missing.')
        return 1
    api = api or Discord(token)
    guilds = api('GET', '/users/@me/guilds')
    gid, chans = guilds[0]['id'], None
    for g in guilds:                                   # the Odds & Ends server is the one with #kalshi-picks
        cs = api('GET', '/guilds/%s/channels' % g['id'])
        if chans is None or matches(cs, 'kalshi-picks'):
            gid, chans = g['id'], cs
    if action in ('whisk3y-layout', 'whisk3y-guides', 'whisk3y-verify', 'whisk3y-finish', 'whisk3y-announce', 'whisk3y-launch'):   # Dec 21 server reorganization
        import whisk3y_layout
        return whisk3y_layout.run(api, gid, chans, action.split('-', 1)[1], mode, only=set(names))   # CHANNELS limits layout and guides
    if action == 'invites':                            # 🔗 let members make invite links (for invite rewards)
        roles = api('GET', '/guilds/%s/roles' % gid)
        ev = next(r for r in roles if r['id'] == gid)
        perms = int(ev['permissions'])
        print('Plan:\n  %s' % ('members can already create invites' if perms & 1 else 'let members (@everyone) create invite links'))
        if perms & 1 or mode != 'apply':
            print('\nNothing to change.' if perms & 1 else '\nPlan only. Run again with mode = apply to do it.')
            return 0
        api('PATCH', '/guilds/%s/roles/%s' % (gid, gid), {'permissions': str(perms | 1)})
        print('Done: members can now create invite links.')
        return 0
    if action == 'lab-pins':                           # 📌 strategy cards pinned in the 🧪 TEST LAB channels (lab_pins.py)
        import lab_pins
        return lab_pins.run(api, gid, chans, mode)
    if action == 'clean-old':                          # 🧹 outdated welcome/rules posts (2026-12-22)
        return clean_old(api, gid, chans, names, mode)
    if action == 'delete-spam':                        # 🧹 members' @everyone ads (2026-12-23)
        return delete_spam(api, gid, chans, names, mode)
    if action == 'plain-names':                        # no emojis in channel or category names
        return plain_names(api, chans, mode)
    if action == 'blueprint':                          # 🥃 WHISK3Y Blueprint V2 channel step
        return blueprint(api, gid, chans, mode)
    if action == 'drop-join-option':                   # remove a join-menu option (2026-12-18: Major Spikes, paid later)
        board = api('GET', '/guilds/%s/onboarding' % gid)
        body, msg = drop_join_option(board, api('GET', '/guilds/%s/roles' % gid), env.get('ROLE', ''))
        print('Plan:\n  %s' % msg)
        if body is None:
            return 0 if msg.startswith('no join-menu option') else 1
        keep, dropped = public_defaults(chans, gid, body['default_channel_ids'])
        body['default_channel_ids'] = keep
        for c in dropped:
            print("  (drops #%s from the join menu's default channels: members can no longer see it)" % c)
        if mode != 'apply':
            print('\nPlan only. Run again with mode = apply to do it.')
            return 0
        api('PUT', '/guilds/%s/onboarding' % gid, body)
        print('Done: join menu updated.')
        return 0
    if action == 'create':                             # ➕ one new text channel in a section, same permissions as the section
        return create(api, gid, chans, names, env.get('NEW_NAME', '').strip(), env.get('TEXT', ''), mode)
    if action == 'app-shape':                          # 🔎 read only: how an outside bot's posts are built, never what they say
        return app_shape(api, chans, names, (env.get('ROLE') or '').strip())
    if action == 'app-only':                           # 🔒 an outside bot: one hidden channel, nothing else
        return app_only(api, gid, chans, names, (env.get('ROLE') or '').strip(), mode)
    if action == 'bot-access':                         # the bot's own posting access
        return bot_access(api, gid, chans, names, mode)
    if action == 'access':                             # 👀 members' access (read-only / chat) to channels or sections
        return access(api, gid, chans, names, env.get('TEXT', ''), mode)
    if action == 'description':                        # 📝 server description
        return description(api, gid, env.get('TEXT', ''), mode)
    if action == 'protect':                            # 🛡️ AutoMod rules (protect.py); no channel names needed
        import protect
        return protect.run(api, gid, chans, mode, norm_channel)
    try:
        steps = plan(chans, action, names, env.get('NEW_NAME', '').strip(), env.get('TEXT', ''))
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    if action == 'join-option':
        board = api('GET', '/guilds/%s/onboarding' % gid)
        roles = api('GET', '/guilds/%s/roles' % gid)
        want = env.get('ROLE', '').strip()
        if want and not any(role_key(r['name']) == role_key(want) for r in roles):
            # 2026-12-18: the role can be made here (mentionable, no permissions), so alert scanners can ping it.
            print('Plan:\n  make the role "%s" (no permissions, mentionable)' % want)
            if mode != 'apply':
                print('\nPlan only. Run again with mode = apply to do it.')
                return 0
            roles = roles + [api('POST', '/guilds/%s/roles' % gid, {'name': want, 'permissions': '0', 'mentionable': True})]
            print('Done: made the role "%s".' % want)
        body, msg = join_option(board, roles, steps[0][1], steps[0][2],
                                env.get('ROLE', ''), env.get('TEXT', ''), env.get('PROMPT') or 'What are you here for?')
        if body is not None:   # Discord refuses the whole menu if a default channel is now private (2026-12-18)
            keep, dropped = public_defaults(chans, gid, body['default_channel_ids'])
            body['default_channel_ids'] = keep
            for c in dropped:
                print('  (drops #%s from the join menu\'s default channels: members can no longer see it)' % c)
        print('Plan:\n  %s' % msg)
        if body is None:
            print('Nothing to change.')
            return 0 if 'already' in msg else 1
        if mode != 'apply':
            print('\nPlan only. Run again with mode = apply to do it.')
            return 0
        api('PUT', '/guilds/%s/onboarding' % gid, body)
        print('Done: join menu updated.')
        return 0
    if action == 'pin':                                # 📌 post (or update) a pinned bot message
        return pin(api, steps[0][1], env.get('NEW_NAME', '').strip(), env.get('TEXT', ''), mode)
    if action == 'move':                               # into a section; the channel keeps its own permissions
        sec = find_section(chans, env.get('NEW_NAME', '').strip())
        if not sec:
            print('Stopped: no section named %r. Nothing was changed.' % env.get('NEW_NAME'))
            return 1
        steps = [(v, c, sec) for v, c, _ in steps]
    print('Plan:')
    for verb, c, detail in steps:
        if verb == 'move':
            print('  move #%s → %s (%s)' % (c['name'], detail['name'], 'stays private' if hidden_from_everyone(c, chans, gid) else 'members can see it'))
            continue
        print('  %s #%s%s' % (verb, c['name'], (' → %s' % detail) if detail else ''))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    steps.sort(key=lambda x: x[0] == 'delete' and x[1].get('type') == CATEGORY)   # a section goes after its channels
    for verb, c, detail in steps:
        if verb == 'delete':
            api('DELETE', '/channels/%s' % c['id'])
        elif verb == 'rename':
            api('PATCH', '/channels/%s' % c['id'], {'name': detail})
        elif verb == 'move':
            body = {'parent_id': detail['id'], 'lock_permissions': False}
            if not c.get('permission_overwrites') and c.get('parent_id'):   # synced: copy the old section's rules first
                old = next((x for x in chans if x['id'] == c['parent_id']), {})
                body['permission_overwrites'] = old.get('permission_overwrites') or []
            api('PATCH', '/channels/%s' % c['id'], body)
            print('Done: moved #%s to %s' % (c['name'], detail['name']))
            continue
        else:
            api('PATCH', '/channels/%s' % c['id'], {'topic': detail})
        print('Done: %s #%s' % (verb, c['name']))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Steps above this line were already done.' % e)
        sys.exit(1)
