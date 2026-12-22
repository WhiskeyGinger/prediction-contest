"""🥃 WHISK3Y server reorganization (owner-approved handoff, 2026-12-21). Run through server_change.py:

ACTION=whisk3y-layout   sections, moves, renames, missing channels and free/premium permissions, in the approved order
ACTION=whisk3y-guides   channel topics and one pinned "about this channel" guide per member-facing channel
ACTION=whisk3y-verify   read-only: works out what a free member, a premium member, a newcomer and the scanner bot can really do
ACTION=whisk3y-finish   steps that would break a live scanner until the scanner update is deployed (see FINISH_*)

Rules it keeps: no channel, message, role or webhook is ever deleted; existing channels are reused by ID; every existing
bot, widget and owner permission stays; a channel's move and its new permissions go in one request, so a premium or private
channel is never briefly public. Nobody is given the Premium Member role here. Pump Calls: only its section and the
premium view change; no publisher is touched. Safe to rerun: anything already right is skipped.
"""
import time
import re

import founders

GUILD = '1464130009223663715'
ROLE = 'Premium Member'
BOTS = {'1575909164377575586': 'Odds & Ends Bot', '1581237807731581030': 'Whisk3y Intelligence'}   # main bot, scanner bot
SERVICE_ROLES = {'Whisk3y Intelligence', 'Whisk3y widget'}

VIEW, SEND, HISTORY, REACT = 1 << 10, 1 << 11, 1 << 16, 1 << 6
EMBED, ATTACH, THREAD_SEND, ADMIN = 1 << 14, 1 << 15, 1 << 38, 1 << 3
READ = VIEW | HISTORY | REACT
CHAT = READ | SEND | EMBED | ATTACH | THREAD_SEND
BOT_POST = VIEW | SEND | EMBED | ATTACH | HISTORY | (1 << 29) | (1 << 51)
BITS = [(VIEW, 'view'), (SEND, 'send'), (HISTORY, 'history')]

# tier: what members get. 'keep' = permissions are not touched at all.
FREE, PREMIUM, PCHAT, PRIVATE, KEEP = 'free', 'premium', 'premium-chat', 'private', 'keep'
# 'pump' = premium can read it, bot permissions stay exactly as they are (the feed is paused).
PUMP = 'pump'
# 'private-unread' = hidden, and the scanner bot has no access: a setting maps #smart-trades to a buy signal as soon as it can
# read it, which would change what the scanners alert on. Needs its own owner decision.
UNREAD = 'private-unread'
SCANNER_BOT = '1581237807731581030'

# (section id or None to create, name, tier for the section itself, [(channel id or None to create, name, tier)])
# Names have no emojis (owner, 2026-12-18) and the sections keep the server's '—NAME—' style.
LAYOUT = [
    ('1575982243640250368', '—START HERE—', FREE, [
        ('1575717969584193627', 'welcome', FREE),
        ('1581329544256954440', 'announcements', FREE),
        ('1581329546655834172', 'how-to-use', FREE),
        ('1581329552641368175', 'notification-roles', FREE),
        (None, 'dashboard', FREE),                            # was #dashboard-preview (owner's onboarding spec, 2026-12-22)
        (None, 'upgrade-to-premium', FREE),
        ('1575720547289927740', 'rules', FREE),               # extra: Discord's rules channel; members could not read its history
        ('1579646673901068288', 'learn', KEEP)]),             # extra: weekly lesson
    ('1584646635684630539', '—FREE INTELLIGENCE—', FREE, [
        ('1579835133609906307', 'x-feed', FREE),
        ('1581331315716923532', 'breaking-news', FREE),
        ('1581331311463764138', 'narrative-alerts', FREE),
        (None, 'market-overview', FREE)]),
    ('1582472584434422002', '—FREE TOKEN DISCOVERY—', FREE, [  # was the empty CRYPTO RADAR
        ('1581031092247466104', 'new-launches', FREE),
        ('1581330051633254561', 'near-graduation', FREE),
        ('1578045595094880368', 'graduates', FREE),
        (None, 'trending-tokens', FREE),
        (None, 'premium-preview', FREE)]),
    ('1581329042290901142', '—PREMIUM SIGNALS—', PREMIUM, [    # was PREMIUM INTELLIGENCE
        (None, 'dashboard-access', PREMIUM),
        ('1581330308303822888', 'volume-spikes', PREMIUM),
        ('1584445066376642660', 'breakouts', PREMIUM),
        ('1584585651356045322', 'live-calls', PREMIUM),        # becomes proven-caller-alerts in whisk3y-finish
        ('1581237184319721583', 'ultimate-meme', PREMIUM),
        ('1581570458829062166', 'top-ranked-tokens', PREMIUM),
        ('1581570459839889512', 'rising-stars', PREMIUM),
        ('1580587849584222308', 'whisk3y-calls', PUMP)]),       # was pump-calls (owner, 2026-12-22)
    # Same section ID: the wallet-confluence scanner refuses to post if this channel's section changes.
    ('1581329047047114832', '—PREMIUM ON-CHAIN INTELLIGENCE—', PREMIUM, [
        ('1578908549679939625', 'smart-money', PREMIUM),
        ('1581330546724966504', 'wallet-confluence', PREMIUM),
        ('1579163558162210947', 'proven-creators', PREMIUM),
        ('1581570460951388250', 'risk-alerts', PREMIUM)]),
    # Same section ID: the performance tracker checks #crypto-results' section the same way.
    ('1581329296096497788', '—PERFORMANCE CENTER—', FREE, [
        ('1581331562316824677', 'crypto-results', FREE),
        (None, 'caller-leaderboard', FREE),
        ('1581331567156924518', 'weekly-performance', FREE),
        ('1575908492089233638', 'weekly-recap', KEEP),         # extra: public weekly insider/Congress recap
        ('1581334075837517985', 'daily-recap', KEEP)]),        # extra: hidden from members, stays hidden
    ('1575721416286797855', '—COMMUNITY—', KEEP, [
        ('1575721873210343495', 'general-chat', KEEP),         # was general
        ('1584302097447526601', 'premium-chat', PCHAT),
        ('1575722409837731900', 'suggestions', KEEP),
        ('1579639445295075349', 'support', KEEP),
        ('1579639443877404682', 'ask-whisk3y', KEEP),          # extras below: visible today, stay visible
        ('1464130009844158472', 'updates', KEEP),
        ('1581334073018683414', 'trade-discussion', KEEP),
        ('1575722248491245648', 'pick-talk', KEEP),
        ('1575722330678894735', 'wins-and-losses', KEEP),
        ('1575722496634781697', 'off-topic', KEEP),
        ('1579646670873043045', 'league', KEEP)]),
    ('1578507685068931254', '—PRIVATE SCANNER OPERATIONS—', PRIVATE, [   # was CRYPTO
        ('1581245370401423381', 'meme-scanner', PRIVATE),
        ('1578611799551377459', 'rug-wallets', PRIVATE),
        ('1581330803609051257', 'bundle-alerts', PRIVATE),
        ('1581499664438403223', 'scanner-health', PRIVATE),
        (None, 'shadow-research', PRIVATE),
        ('1575140104014397550', 'bot-logs', PRIVATE),          # was error-log (same webhook)
        ('1582247870973608026', 'smart-trades', UNREAD),      # extras: scanner feeds members could not see before either
        ('1581043633568612412', 'pump-alpha', PRIVATE),
        ('1580383820388245615', 'whisk3y-meme-scanner', PRIVATE)]),
]
# Sections outside the approved eight: order only, nothing else changes. All are hidden from members today.
BELOW = ['1575912951620046935', '1578507686637473924', '1583671703878500384', '1581329291881357438']   # sports, admin, sniper, live
APPROVED = 40   # channels named in the handoff (its text says 41; its lists add up to 40)

# After the scanner update is live. Before that the caller scanner would lose #live-calls, and dropping the old placeholder
# marker would turn two output channels into scanner inputs.
FINISH_RENAME = [('1584585651356045322', 'live-calls', 'proven-caller-alerts')]
FINISH_TOPICS = ('narrative-alerts', 'near-graduation')
# These boards are filled by the scanner update; until whisk3y-finish has run, their guide says so.
PENDING = ('market-overview', 'trending-tokens', 'premium-preview', 'caller-leaderboard')
PENDING_NOTE = '\n\n**Status:** starting soon. Nothing is posted here yet.'
PLACEHOLDER = 'WHISK3Y LAYOUT PLACEHOLDER'


def norm(s):
    return re.sub(r'[^a-z0-9]+', '-', (s or '').lower()).strip('-')


def overwrite(ow, target, kind, allow, deny):
    """Set only these bits for one role (kind 0) or user (kind 1); every other bit and overwrite stays."""
    out = [dict(o) for o in ow]
    cur = next((o for o in out if o['id'] == target and int(o['type']) == kind), None)
    if cur is None:
        cur = {'id': target, 'type': kind, 'allow': '0', 'deny': '0'}
        out.append(cur)
    cur['allow'] = str((int(cur['allow']) | allow) & ~deny)
    cur['deny'] = str((int(cur['deny']) | deny) & ~allow)
    return out


def target_overwrites(ow, gid, premium, tier, roles, section=False):
    """The channel's (or section's) permissions after the change. Pure."""
    ow = [dict(o) for o in ow or []]
    if tier == KEEP:
        return ow
    if tier == FREE:
        ow = overwrite(ow, gid, 0, READ, SEND)
    else:
        ow = overwrite(ow, gid, 0, 0, VIEW | SEND)
    if tier in (PREMIUM, PUMP):
        ow = overwrite(ow, premium, 0, READ, SEND)
    elif tier == PCHAT:
        ow = overwrite(ow, premium, 0, CHAT, 0)
    if tier in (PREMIUM, PUMP, PCHAT):                         # the owner's phone widget and scanner bot keep reading
        for r in roles:
            if r.get('managed') and r['name'] in SERVICE_ROLES:
                ow = overwrite(ow, r['id'], 0, VIEW | HISTORY, 0)
    if tier == UNREAD:
        return [o for o in ow if not (o['id'] == SCANNER_BOT and int(o['type']) == 1)]
    if tier != PUMP and not section:
        for bot in BOTS:
            ow = overwrite(ow, bot, 1, BOT_POST, 0)
    return ow


def key(ow):
    return sorted((o['id'], int(o['type']), int(o['allow']), int(o['deny'])) for o in ow or []
                  if int(o['allow']) or int(o['deny']))


def effective(base, ow, gid, role_ids=(), user=None):
    """Discord's own rule order: server permissions, @everyone, roles together, then the user."""
    if base & ADMIN:
        return (1 << 53) - 1
    by = {(o['id'], int(o['type'])): o for o in ow or []}
    p = base
    o = by.get((gid, 0))
    if o:
        p = (p & ~int(o['deny'])) | int(o['allow'])
    allow = deny = 0
    for r in role_ids:
        o = by.get((r, 0))
        if o:
            allow |= int(o['allow'])
            deny |= int(o['deny'])
    p = (p & ~deny) | allow
    o = by.get((user, 1)) if user else None
    if o:
        p = (p & ~int(o['deny'])) | int(o['allow'])
    return p if p & VIEW else 0


def premium_role(roles, required=True):
    hit = [r for r in roles if r['name'] == ROLE]
    if len(hit) != 1 and (required or hit):
        raise ValueError('expected one %r role, found %d' % (ROLE, len(hit)))
    if hit and (hit[0].get('managed') or int(hit[0].get('permissions', 0))):
        raise ValueError('the %s role has server permissions it should not have' % ROLE)
    return hit[0] if hit else None


def check_no_bypass(api, gid, by_id, roles, premium):
    """Stop if a person or ordinary role other than Premium Member could see a premium or private channel."""
    role = {r['id']: r for r in roles}
    owner = api('GET', '/guilds/%s' % gid).get('owner_id')
    seen = {}
    for _, _, _, chans in LAYOUT:
        for cid, name, tier in chans:
            if tier not in (PREMIUM, PCHAT, PRIVATE, UNREAD, PUMP) or not cid:
                continue
            for o in by_id[cid].get('permission_overwrites') or []:
                if not int(o['allow']) & VIEW or o['id'] in (gid, premium) or o['id'] in BOTS or o['id'] == owner:
                    continue
                if int(o['type']) == 0:
                    if not role.get(o['id'], {}).get('managed'):
                        raise ValueError('another role can see #%s' % name)
                else:
                    if o['id'] not in seen:
                        seen[o['id']] = bool((api('GET', '/guilds/%s/members/%s' % (gid, o['id'])).get('user') or {}).get('bot'))
                    if not seen[o['id']]:
                        raise ValueError('a member has their own access to #%s' % name)


def layout_plan(chans, roles, gid):
    """[(verb, id or None, body, line)] for everything not already right. Raises ValueError before anything changes."""
    by_id = {c['id']: c for c in chans}
    premium = premium_role(roles)['id']
    named = {}
    for c in chans:
        if c.get('type') in (0, 5):
            named.setdefault(norm(c['name']), []).append(c)
    steps = []
    for sid, sname, stier, items in LAYOUT:
        sec = by_id.get(sid)
        if not sec or sec.get('type') != 4:
            raise ValueError('section %s (%s) is missing' % (sname, sid))
        patch, what = {}, []
        if sec['name'] != sname:
            patch['name'] = sname
            what.append('rename from %s' % sec['name'])
        ow = target_overwrites(sec.get('permission_overwrites'), gid, premium, stier, roles, section=True)
        if key(ow) != key(sec.get('permission_overwrites')):
            patch['permission_overwrites'] = ow
            what.append('%s access' % stier)
        if patch:
            steps.append(('patch', sid, patch, 'section %s: %s' % (sname, ', '.join(what))))
        for cid, name, tier in items:
            if cid is None:
                hit = named.get(name) or []
                if len(hit) > 1:
                    raise ValueError('two channels are called #%s' % name)
                if not hit:
                    steps.append(('create', None, {'name': name, 'type': 0, 'parent_id': sid, 'topic': GUIDES[name][0],
                                                   'permission_overwrites': target_overwrites([], gid, premium, tier, roles)},
                                  'create #%s in %s (%s)' % (name, sname, tier)))
                    continue
                cid = hit[0]['id']
            c = by_id.get(cid)
            if not c:
                raise ValueError('#%s (%s) is missing' % (name, cid))
            patch, what = {}, []
            finished = any(cid == i and c['name'] == new for i, _, new in FINISH_RENAME)
            if c['name'] != name and not finished:
                if any(x['id'] != cid for x in named.get(name) or []):
                    raise ValueError('#%s already exists as another channel' % name)
                patch['name'] = name
                what.append('rename from #%s' % c['name'])
            if c.get('parent_id') != sid:
                patch.update(parent_id=sid, lock_permissions=False)
                what.append('move from %s' % (by_id.get(c.get('parent_id')) or {'name': 'no section'})['name'])
            ow = target_overwrites(c.get('permission_overwrites'), gid, premium, tier, roles)
            if key(ow) != key(c.get('permission_overwrites')):
                patch['permission_overwrites'] = ow
                what.append('%s access' % tier)
            elif 'parent_id' in patch:
                patch['permission_overwrites'] = ow            # sent along so a move can never sync to the section
            if patch:
                steps.append(('patch', cid, patch, '#%s: %s' % (name, ', '.join(what))))
    return steps


def order_body(chans):
    """Section and channel positions in the approved order (only when something is out of order)."""
    by_id = {c['id']: c for c in chans}
    by_name = {norm(c['name']): c['id'] for c in chans if c.get('type') in (0, 5)}
    secs = [s[0] for s in LAYOUT] + [i for i in BELOW if i in by_id]
    body = []
    if [i for i in sorted(secs, key=lambda i: (by_id[i]['position'], int(i)))] != secs:
        body += [{'id': i, 'position': n} for n, i in enumerate(secs)]
    for sid, _, _, items in LAYOUT:
        want = [cid or by_name.get(name) for cid, name, _ in items]
        want = [i for i in want if i]
        if sorted(want, key=lambda i: (by_id[i]['position'], int(i))) != want:
            body += [{'id': i, 'position': n} for n, i in enumerate(want)]
    return body


def layout(api, gid, chans, mode, only=None):
    """only = channel names from LAYOUT: change just those channels, leave the rest of the server and the order alone."""
    roles = api('GET', '/guilds/%s/roles' % gid)
    steps = layout_plan(chans, roles, gid)
    if only:
        ids = {cid for _, _, _, items in LAYOUT for cid, name, _ in items if cid and name in only}
        if len(ids) != len(only):
            raise ValueError('not in the layout: %s' % ', '.join(sorted(only)))
        steps = [s for s in steps if s[1] in ids]
    check_no_bypass(api, gid, {c['id']: c for c in chans}, roles, premium_role(roles)['id'])
    print('Plan: %d changes, no deletions' % len(steps) if steps else 'Sections, channels and permissions are already right.')
    for *_, line in steps:
        print('  ' + line)
    if mode != 'apply':
        if not only:
            print('  then put everything in the approved order')
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for verb, cid, body, line in steps:
        if verb == 'create':
            api('POST', '/guilds/%s/channels' % gid, body)
        else:
            api('PATCH', '/channels/%s' % cid, body)
        print('Done: ' + line)
    if only:
        return 0
    chans = api('GET', '/guilds/%s/channels' % gid)
    order = order_body(chans)
    if order:
        api('PATCH', '/guilds/%s/channels' % gid, order)
        print('Done: order set')
    return verify(api, gid)


def verify(api, gid):
    """Read-only. Works out real access per person type and compares it with the approved layout. 0 = all good."""
    chans = api('GET', '/guilds/%s/channels' % gid)
    roles = api('GET', '/guilds/%s/roles' % gid)
    by_id = {c['id']: c for c in chans}
    by_name = {norm(c['name']): c for c in chans if c.get('type') in (0, 5)}
    base = {r['id']: int(r['permissions']) for r in roles}
    every = base[gid]
    prem = premium_role(roles)['id']
    newcomer = next((r['id'] for r in roles if 'Newcomer' in r['name']), None)
    bot_roles = {b: [r['id'] for r in roles if (r.get('tags') or {}).get('bot_id') == b] for b in BOTS}
    bad, rows, checked = [], [], 0

    def can(c, role_ids=(), user=None):
        b = every
        for r in role_ids:
            b |= base.get(r, 0)
        return effective(b, c.get('permission_overwrites'), gid, role_ids, user)

    def say(bits):
        return '+'.join(n for b, n in BITS if bits & b) or 'nothing'
    for sid, sname, _, items in LAYOUT:
        for cid, name, tier in items:
            c = by_id.get(cid) if cid else by_name.get(name)
            if not c:
                bad.append('#%s is missing' % name)
                continue
            checked += 1
            if c.get('parent_id') != sid:
                bad.append('#%s is not in %s' % (name, sname))
            free, paid = can(c), can(c, [prem])
            both = can(c, [prem, newcomer]) if newcomer else paid
            bot = can(c, bot_roles['1581237807731581030'], '1581237807731581030')
            rows.append('  %-22s %-13s free: %-20s premium: %-20s scanner bot: %s' % ('#' + c['name'], tier, say(free), say(paid), say(bot)))
            if tier == FREE and (not free & VIEW or free & SEND or not paid & VIEW):
                bad.append('#%s should be readable, not writable, for everyone' % name)
            if tier in (PREMIUM, PUMP) and (free & VIEW or not paid & VIEW or paid & SEND or not both & VIEW):
                bad.append('#%s should be premium read-only' % name)
            if tier == PCHAT and (free & VIEW or not paid & SEND):
                bad.append('#%s should be premium chat' % name)
            if tier in (PRIVATE, UNREAD) and (free & VIEW or paid & VIEW):
                bad.append('#%s should be hidden from all members' % name)
            if tier == UNREAD and bot & VIEW:
                bad.append('the scanner bot should not read #%s' % name)
            if tier not in (KEEP, UNREAD) and not bot & VIEW:
                bad.append('the scanner bot cannot read #%s' % name)
    managed = {c['id'] for c in chans if c.get('parent_id') in {s[0] for s in LAYOUT}}
    for c in chans:                                            # everything outside the eight sections must stay hidden
        if c.get('type') in (0, 5) and c['id'] not in managed and (can(c) & VIEW or can(c, [prem]) & VIEW):
            bad.append('#%s is outside the layout but members can see it' % c['name'])
    if any('kalshi' in norm(c['name']) for c in chans):
        bad.append('a Kalshi channel exists')
    board = api('GET', '/guilds/%s/onboarding' % gid)
    if any(prem in (o.get('role_ids') or []) for p in board.get('prompts') or [] for o in p.get('options') or []):
        bad.append('members can give themselves the premium role in the join menu')
    try:                                                       # head count only: this log is public, so no names or ids
        people = [m for m in api('GET', '/guilds/%s/members?limit=1000' % gid) or [] if not (m.get('user') or {}).get('bot')]
        fid = next((r['id'] for r in roles if r['name'] == founders.FOUNDER), None)
        print('\nPeople: %d members, %d with premium, %d founding members, %d newcomers waiting' % (
            len(people), sum(prem in m.get('roles', []) for m in people), sum(fid in m.get('roles', []) for m in people if fid),
            sum(newcomer in m.get('roles', []) for m in people if newcomer)))
    except (RuntimeError, AttributeError, TypeError) as e:
        print('\nPeople: count unavailable (%s)' % str(e)[:80])
    print('\nReal access (%d channels checked):' % checked)
    print('\n'.join(rows))
    print('\n' + ('PROBLEMS:\n  ' + '\n  '.join(bad) if bad else 'VERIFIED: every channel has the approved access.'))
    return 1 if bad else 0


# ── topics and pinned guides ─────────────────────────────────────────────────────────────────────────────────────────────
# name: (topic, pinned title, pinned text). {#name} becomes a channel link. No token addresses or $tickers in here: scanners
# read some of these channels.
RISK = '\n\n*Research only, not financial advice. Most meme coins go to zero.*'
DASH = 'https://whisk3y-live-feed.sphelps693.workers.dev/cc/'
GUIDES = {
    'welcome': ('Start here: what this server is, what each section does, and what is free.', 'WHISK3Y ALPHA',   # owner's mockup, 2026-12-22
        '-# Crypto Intelligence • Solana • Memecoins\n\nWelcome to WHISK3Y ALPHA! Get real-time market alerts, verified wallet activity, '
        'volume spikes and breakout detection.\n\n**All membership features are currently free.**'),
    'rules': (None, None, None),
    'announcements': ('Official WHISK3Y announcements.', 'Announcements', 'Server news: new features, changes and outages. Only staff post here.'),
    'how-to-use': ('How to read WHISK3Y alerts, step by step.', 'How to use WHISK3Y',
        '**1. Know what kind of post it is**\n• **Live**: happening now (premium signals)\n• **Delayed**: an older premium alert, always labeled ({#premium-preview})\n• **Historical**: measured results ({#crypto-results}, {#weekly-performance})\n• **Research**: an observation still being tested, not a recommendation\n\n'
        '**2. Read a token card**\n• **Market cap / FDV**: the coin\'s total value at the current price\n• **Liquidity**: how much money is in the pool. Low liquidity means you may not be able to sell\n• **Volume**: how much was traded in that time\n• **Contract address**: the coin\'s only true ID. Names are copied all the time, so compare the full address\n\n'
        '**3. Check before you act**\n"Unknown" never means safe. A spike can be manipulated or over in minutes.\n\nQuestions? {#ask-whisk3y} or {#support}.' + RISK),
    'notification-roles': ('Choose which alerts ping you.', 'Choose your notifications',
        'Tap the server name at the top, then **Channels & Roles**, and pick the alerts you want. You can change it any time.\n\nTo quiet one channel, press and hold it and choose **Mute**.'),
    'upgrade-to-premium': ('What premium includes and how to get it.', 'WHISK3Y Premium',
        '**What premium adds**\n• Live signals: volume spikes, breakouts, proven caller alerts, ultimate meme, top ranked tokens, rising stars\n• On-chain intelligence: smart money, wallet confluence, proven creators, risk alerts\n• Premium chat\n• The WHISK3Y web dashboard. See {#dashboard}\n\n'
        '**How to join**\nPremium sign-up is not open yet. Price and sign-up steps will be posted here and in {#announcements} first. Until then, access is by invitation from the owner. Ask in {#support}.\n\n'
        '**Free stays free**\nEverything outside the premium sections stays open to everyone.\n\n*Trading involves risk. Signals do not guarantee profits. Automated Pump Calls are paused.*'),
    'x-feed': ('Posts from the crypto X accounts we follow. Information only, not advice.', 'About this feed', '**Live.** Posts from crypto and market accounts we follow, copied here as they appear.\n\nA post is one person\'s opinion. It is not a WHISK3Y signal.'),
    'breaking-news': ('Crypto headlines from free news feeds, as they are published.', 'About this feed', '**Live.** Headlines from public crypto news feeds. Open the link and read the source before reacting.'),
    'narrative-alerts': ('Themes picking up on crypto X: how many posts and accounts mention them.', 'About this feed', '**Research.** A theme that several accounts started talking about in the last hour.\n\nIt counts mentions only. It does not predict a price or point to a specific coin.'),
    'market-overview': ('Solana meme coin market summary, updated about every hour.', 'About this board', '**Live board.** One message that updates itself about every hour: token activity, launches, graduations and trending themes.\n\nIt covers what our scanners see, not the whole market.'),
    'new-launches': ('New Pump.fun tokens as they launch. New does not mean good.', 'About this feed', '**Live.** Brand-new Pump.fun tokens.\n\nA launch is not a recommendation. Most new tokens fail within hours, and some launches are missed or late.' + RISK),
    'near-graduation': ('Tokens getting close to leaving the Pump.fun bonding curve.', 'About this feed', '**Status: still being tested. No alerts have been posted yet.**\n\nThis channel is for tokens whose Pump.fun bonding curve is nearly full. When it fills, the coin moves to an open trading pool ("graduates").\n\nMany never make it, and the figures are samples that can be a few minutes old.' + RISK),
    'graduates': ('Coins that just left Pump.fun, safety-checked. Paper trades only.', 'About this feed', '**Research.** Coins that just graduated from Pump.fun and passed our safety checks. Each alert is followed with simulated money so wins and losses both count.' + RISK),
    'trending-tokens': ('The most-traded Pump.fun tokens right now. Activity only, no signals.', 'About this board', '**Live board.** The Pump.fun tokens with the most trading in the last hour, with address, basic market data and a chart link.\n\nIt is sorted by trading volume and nothing else. Being on the list is not a signal, and coins premium members were just alerted to are left out for a while.' + RISK),
    'premium-preview': ('Delayed examples of premium alerts, picked by a fixed rule before the result is known.', 'About this feed', '**Delayed, not live.** Real premium alerts, shown at least 30 minutes late with their original time and what happened since.\n\nThe first premium alert of each three-hour block is shown, win or lose. That rule is fixed in advance, so results are not cherry-picked.\n\nThese are examples, not trades to copy. See {#upgrade-to-premium}.'),
    'dashboard-access': ('How to open the WHISK3Y dashboard. Premium members only.', 'WHISK3Y dashboard access',
        '**Status: sign-in is open.**\n\n**Dashboard**\n' + DASH + '\n\n**Get in**\n1. Open the dashboard link\n2. Tap **Sign in with Discord**\n3. Use the Discord account that has premium here\nNo new account or password needed. We only ask Discord who you are.\n\n**Inside**\nLive Calls, Volume Spikes, Breakouts, the premium channels, and Premium Chat, where you can read and write.\n\n'
        '**On your phone**\niPhone: open the page in Safari, tap Share, then **Add to Home Screen**. Android: open it in Chrome, tap the menu, then **Add to Home screen**.\n\n'
        '**Trouble?**\n• "No premium yet": new members get it within about 15 minutes, brand-new Discord accounts after about a day\n• Link expired: open the dashboard in your normal browser and try again\n• Anything else: {#support}. We never ask for your Discord password'),
    'volume-spikes': (None, 'About this feed', '**Live.** Pump.fun coins trading far above their own pace for the past hour.\n\n**×5** means five times the usual five-minute volume. The card then tracks the price since the alert.\n\nA spike can be manipulated or already over.' + RISK),
    'breakouts': ('Coins gaining price and volume together over the last hour. Research only.', 'About this feed', '**Live research.** Every coin on the dashboard\'s Breakouts list, posted once a day at most: up at least 15% in the last hour, with real volume and liquidity.\n\n**Read the safety checks.** Coins with warnings are posted too, and marked. Red means do not trust it. A breakout can reverse at any time.' + RISK),
    'live-calls': (None, 'About this feed', '**Live research.** On-chain buys by the verified wallets of known Pump.fun callers. This is separate from automated Pump Calls.\n\nEvery caller buy on the dashboard\'s Live Calls list is posted here too, so expect a lot of posts.\n\n**Not every caller is proven.** The card says "watchlist" until a caller has earned a tier from results we measured ourselves. Several callers on one coin, or a proven caller, send a notification; the rest arrive silently. Coins with warnings are marked. Callers can sell at any time.' + RISK),
    'ultimate-meme': ('Our strictest research calls: top score plus an independent signal.', 'About this feed', '**Research preview.** The highest-scoring coins that also have an independent WHISK3Y signal behind them. A few a day at most.\n\nThe score is still being tested. It is not a probability of profit.' + RISK),
    'top-ranked-tokens': (None, 'About this board', '**Live board.** The ten best-scoring eligible coins, in one message that updates itself.\n\nThe score mixes momentum, participation, safety and our own signals. Missing data scores zero.' + RISK),
    'rising-stars': (None, 'About this feed', '**Live research.** Coins whose score jumped at least eight points in about five minutes and passed every gate.' + RISK),
    'pump-calls': ('PAUSED: automated Pump Calls are being validated. Older posts are kept as history.', 'Automated Pump Calls are paused', '**Status: paused.** Automated Pump Calls are going through more validation, so nothing new is posted here.\n\nEverything below is history, not a live signal. The feed returns only when the owner approves it. {#announcements} will say so first.\n\nProven caller alerts are a separate feature and keep running.'),
    'whisk3y-calls': ('🧪 Testing: coins that several wallets we track are buying. Paper trades only, not advice.', 'Whisk3y Calls: live test',
        '**Status: 🧪 live test.** This strategy is unproven. Every call is a simulated trade.\n\n**When a call is posted**\n1. At least two wallets we track buy the same coin within 10 minutes, and none of them sells\n2. The coin passes our safety checks\n3. It dips, then starts to recover\n\n'
        '**Reading a card**\nThe card updates about every minute and ends with the result, win or loss. It also shows the record of every finished call.\n\n**Your result will differ.** Trades here can end within minutes and you will get a different price. Quiet hours are normal.\n\nOlder posts below are history from Pump Calls.' + RISK),
    'smart-money': ('Wallets that keep buying early, and the coins they are buying. Research only.', 'About this feed', '**Research.** Wallets that bought several coins early before they ran, and new coins they show up in.\n\nA good record can be luck, and these wallets can sell before you see the post.' + RISK),
    'wallet-confluence': ('Two or more tracked wallets buying the same coin within 15 minutes.', 'About this feed', '**Live research.** One card when at least two tracked wallets buy the same coin within 15 minutes and none of them sold.\n\nTwo wallets can belong to one person. Quiet days are normal.' + RISK),
    'proven-creators': ('Creators whose earlier coins did well, and their new launches.', 'About this feed', '**Research.** Pump.fun creators with good earlier coins, and what they launch next.\n\nPast coins say little about the next one.' + RISK),
    'risk-alerts': ('Warnings on coins WHISK3Y already flagged: rug flags, pulled liquidity, crashes, creator selling.', 'About this feed', '**Live.** Warnings about coins posted in the premium feeds during the last 24 hours: a rug flag, liquidity pulled, a crash, or the creator selling.\n\nNo warning does not mean a coin is safe.' + RISK),
    'crypto-results': ('Daily measured results of scanner alerts, wins and losses.', 'How to read the results', '**Historical.** What happened to alert prices 5, 15, 30 and 60 minutes later, for every tracked alert.\n\nThese are price changes, not trading profits: no fees, slippage or exits. Alerts we could not measure are counted as missing, not left out.'),
    'caller-leaderboard': ('Callers ranked by results WHISK3Y measured itself.', 'How to read the leaderboard', '**Historical.** Callers ranked only on buys we measured ourselves, with the number of measured calls and the period.\n\n"Not enough data" means exactly that. A caller needs at least 15 finished calls to be ranked. No live calls are shown here.'),
    'weekly-performance': ('Weekly scanner results: every win and loss counts.', 'How to read the weekly report', '**Historical.** Results per scanner for the week: how many alerts, how many were measured, how many were up or down, and the median.\n\nEach report says what counts as a success and what is missing. Past results do not predict future ones.'),
    'general-chat': (None, 'General chat', 'Open to everyone. Say hi, ask questions, talk markets.\n\nNo unsolicited promotion, and never share a password, seed phrase or private key. Staff will never ask for one.'),
    'premium-chat': (None, 'Premium chat', 'For premium members. Talk through setups and share what you see.\n\nOpinions only, not financial advice. Please keep premium alerts inside the premium channels.'),
    'suggestions': (None, 'Suggestions', 'Open to everyone. Post one idea per message and react to the ones you like.'),
    'support': (None, 'Support', 'Open to everyone. Write what you need and a private ticket opens with just you and the owner.\n\nNever post a password, seed phrase or private key.'),
}
PROMO = (
    'One membership. Two powerful platforms.\n\nYour WHISK3Y Premium membership includes access to both our exclusive Discord intelligence channels and our dedicated web dashboard.\n\n'
    '**⚡ Premium Features**\n• Live volume spike alerts\n• Breakout detection\n• Smart money tracking\n• Wallet confluence\n• Advanced token rankings\n• On-chain intelligence\n• Risk intelligence\n• Performance tracking\n\n'
    '**📱 Intelligence Anywhere**\nAccess the dashboard from your phone, tablet or computer. No additional subscription required.\n\n**Discord + Dashboard. One membership.**\n\n'
    'Dashboard:\n' + DASH + '\n\nVisit {#upgrade-to-premium} to unlock premium access.\n\n'
    '*Automated Pump Calls are currently paused. Trading involves risk, and signals do not guarantee profits.*\n\n**Status:** sign-in is open. Premium members tap **Sign in with Discord**.')
GUIDES['dashboard'] = ('The WHISK3Y live dashboard: the link and how to sign in.', '🖥️ WHISK3Y Live Dashboard',   # was #dashboard-preview (2026-12-22)
    'Live alerts, wallet activity and token rankings in your browser, on your phone or computer.\n\n**Get in**\n1. Tap **Open Live Dashboard** below\n'
    '2. Tap **Sign in with Discord**\n3. Use this Discord account. No password needed.\n\n**All membership features are currently free.** The bot gives every '
    'member premium by itself within about 15 minutes (brand-new Discord accounts after about a day). Nothing to request.\n\n'
    '**Link**\n' + DASH + '\n\nTrouble? Ask in {#support}.' + RISK)
# Link buttons under a pinned guide (owner's mockup, 2026-12-22): every new member is one tap from the dashboard.
BUTTONS = {'welcome': ('Open Live Dashboard', DASH), 'dashboard': ('Open Live Dashboard', DASH)}
# The owner's logo (2026-12-22), shown top-right on these cards. Served from this public repo's main branch.
LOGO = 'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/assets/whisk3y-logo.png'
LOGO_ON = ('welcome', 'dashboard')
# Earlier titles of a guide, so the new one edits the same pin instead of posting a second one.
OLD_TITLES = {'welcome': 'Welcome to WHISK3Y Intelligence', 'dashboard': '🖥️ WHISK3Y INTELLIGENCE DASHBOARD'}
GUIDES['learn'] = ('One short lesson a week for beginners: reading token cards, liquidity, rug pulls, paper trading.', None, None)
GUIDES['league'] = ('Paper league: tap 🎯 under a graduate alert within 10 minutes to follow it with $10 paper. Not real money, not advice.', None, None)
GUIDES['trade-discussion'] = ('Talk trades and setups. Opinions only, not advice.', None, None)
GUIDES['weekly-recap'] = ('Weekly recap of past alerts. Paper results only, not advice.', None, None)
GUIDES['shadow-research'] = ('Private: paper-only research that is never posted to members.', None, None)
GUIDES['proven-caller-alerts'] = ('Verified Pump.fun caller wallets: real on-chain buys. Research, separate from Pump Calls.',) + GUIDES['live-calls'][1:]
# Outdated guides by our own bot (they advertise Kalshi and channels that no longer exist): unpinned, never deleted.
OLD_PINS = {'welcome': 'Welcome to Odds & Ends'}
COLORS = {PREMIUM: 0xD6A54C, PCHAT: 0xD6A54C, PUMP: 0x80848E}


def guide_body(name, tier, ids):
    _, title, text = GUIDES[name]
    if name == 'upgrade-to-premium' and founders.settings()['open']:
        text = founders.UPGRADE
    link = lambda m: '<#%s>' % ids[m.group(1)] if m.group(1) in ids else '#' + m.group(1)
    body = {'embeds': [{'title': title, 'description': re.sub(r'\{#([a-z0-9-]+)\}', link, text), 'color': COLORS.get(tier, 0x23A55A),
                        'footer': {'text': 'WHISK3Y Intelligence'}}], 'allowed_mentions': {'parse': []}}
    if name in LOGO_ON:
        body['embeds'][0]['thumbnail'] = {'url': LOGO}
    if name in BUTTONS:
        label, url = BUTTONS[name]
        body['components'] = [{'type': 1, 'components': [{'type': 2, 'style': 5, 'label': label, 'url': url}]}]
    return body


def _buttons(msg):
    return [(b.get('label'), b.get('url')) for row in msg.get('components') or [] for b in row.get('components') or []]


def same_embed(msg, body):
    a, b = (msg.get('embeds') or [{}])[0], body['embeds'][0]
    return (all((a.get(k) or '').strip() == (b[k] or '').strip() for k in ('title', 'description')) and a.get('color') == b['color']
            and _buttons(msg) == _buttons(body) and (a.get('thumbnail') or {}).get('url') == (b.get('thumbnail') or {}).get('url'))


def guides(api, gid, chans, mode, only=None):
    """Topics and pinned guides. Edits its own pin in place, so a rerun never posts twice."""
    me = api('GET', '/users/@me')['id']
    by_id = {c['id']: c for c in chans}
    by_name = {norm(c['name']): c for c in chans if c.get('type') in (0, 5)}
    ids = {n: c['id'] for n, c in by_name.items()}
    waiting = any(by_id[i]['name'] == old for i, old, _ in FINISH_RENAME)
    failed = 0
    for _, _, _, items in LAYOUT:
        for cid, name, tier in items:
            c = by_id.get(cid) if cid else by_name.get(name)
            if not c or name not in GUIDES or (only and name not in only):
                continue
            guide = norm(c['name']) if norm(c['name']) in GUIDES else name
            topic, title, _ = GUIDES[guide]
            hold = name in FINISH_TOPICS and not only and (c.get('topic') or '').startswith(PLACEHOLDER)
            todo = []
            if topic and topic != (c.get('topic') or '') and not hold:
                todo.append('topic')
            old = body = None
            stale = []
            if title:
                body = guide_body(guide, tier, ids)
                if waiting and name in PENDING:
                    body['embeds'][0]['description'] += PENDING_NOTE
                pins = api('GET', '/channels/%s/pins' % c['id']) or []
                titles = {title} | ({GUIDES['pump-calls'][1], 'Whisk3y Calls: in testing'} if name == 'whisk3y-calls' else set()) | ({GUIDES[name][1]} if name in GUIDES else set()) | ({OLD_TITLES[guide]} if guide in OLD_TITLES else set())
                old = next((m for m in pins if (m.get('author') or {}).get('id') == me and any(e.get('title') in titles for e in m.get('embeds') or [])), None)
                stale = [m for m in pins if OLD_PINS.get(name) and (m.get('author') or {}).get('id') == me
                         and any(OLD_PINS[name] in (e.get('title') or '') for e in m.get('embeds') or [])]
                if stale:
                    todo.append('unpin the old guide')
                if not old or not same_embed(old, body):
                    todo.append('update pin' if old else 'pin')
            if hold:
                print('  #%s: topic waits for the scanner update' % c['name'])
            if not todo:
                continue
            print('  #%s: %s' % (c['name'], ', '.join(todo)))
            if mode != 'apply':
                continue
            try:
                if 'topic' in todo:
                    api('PATCH', '/channels/%s' % c['id'], {'topic': topic})
                for m in stale:
                    api('DELETE', '/channels/%s/pins/%s' % (c['id'], m['id']))
                if 'update pin' in todo:
                    api('PATCH', '/channels/%s/messages/%s' % (c['id'], old['id']), body)
                elif 'pin' in todo:
                    msg = api('POST', '/channels/%s/messages' % c['id'], dict(body, flags=1 << 12))   # silent: no notification
                    api('PUT', '/channels/%s/pins/%s' % (c['id'], msg['id']))
                    for m in api('GET', '/channels/%s/messages?after=%s&limit=10' % (c['id'], msg['id'])) or []:
                        if m.get('type') == 6 and (m.get('author') or {}).get('id') == me:   # our own "pinned a message" notice
                            api('DELETE', '/channels/%s/messages/%s' % (c['id'], m['id']))
            except RuntimeError as e:
                failed += 1
                print('  FAILED #%s: %s' % (c['name'], str(e)[:160]))
    print('\nPlan only. Run again with mode = apply to do it.' if mode != 'apply' else 'Done: guides are in place.' if not failed else '%d channel(s) failed.' % failed)
    return 1 if failed else 0


def finish(api, gid, chans, mode):
    by_id = {c['id']: c for c in chans}
    todo = [(i, new) for i, old, new in FINISH_RENAME if by_id[i]['name'] == old]
    for i, new in todo:
        if any(norm(c['name']) == new for c in chans):
            raise ValueError('#%s already exists' % new)
        print('  rename #%s -> #%s' % (by_id[i]['name'], new))
        if mode == 'apply':
            api('PATCH', '/channels/%s' % i, {'name': new})
    if mode == 'apply':
        chans = api('GET', '/guilds/%s/channels' % gid)
    return guides(api, gid, chans, mode, only=set(FINISH_TOPICS) | set(PENDING) | {old for _, old, _ in FINISH_RENAME})


def announce(api, gid, chans, mode):
    """Post the Founding Member announcement once, only while the switch is on."""
    if not founders.settings()['open']:
        print('Founders are switched off (founders.json). This is what would be posted in #announcements:\n')
        print(founders.TITLE + '\n\n' + founders.ANNOUNCEMENT)
        return 0 if mode == 'plan' else 1
    ch = next(c for c in chans if norm(c['name']) == 'announcements' and c.get('type') in (0, 5))
    old = api('GET', '/channels/%s/messages?limit=50' % ch['id']) or []
    if any(e.get('title') == founders.TITLE for m in old for e in m.get('embeds') or []):
        print('Already announced.')
        return 0
    print('Post in #announcements: ' + founders.TITLE)
    if mode == 'apply':
        api('POST', '/channels/%s/messages' % ch['id'], {'embeds': [{'title': founders.TITLE, 'description': founders.ANNOUNCEMENT, 'color': 0xD6A54C,
                                                                    'footer': {'text': 'WHISK3Y Intelligence'}}], 'allowed_mentions': {'parse': []}})
        print('Done: announced.')
    return 0


# ── what a new member meets first ────────────────────────────────────────────────────────────────────────────────────────
DESCRIPTION = 'Automated Solana and Pump.fun research: live alerts, risk warnings and honest results. Free while in early access.'
# Owner's onboarding spec (2026-12-22): new members start with these 7 channels, then pick alerts in ONE question. Members
# only see default channels plus the ones they pick, so each choice puts its channels in the sidebar; its 🔔 role is optional
# pings. Premium itself is never a join-menu choice: founders.py gives it to everyone while it is free.
DEFAULT_CHANNELS = ('welcome', 'dashboard', 'rules', 'how-to-use', 'announcements', 'general-chat', 'support')
ALERTS_TITLE = 'Which alerts are you interested in?'
ALERTS = [  # (emoji, title, description, role, channels)
    ('📈', 'Volume Spikes', 'Coins whose trading volume suddenly jumps', '🔔 Volume Spikes', ('volume-spikes',)),
    ('🚀', 'Breakouts', 'Price and volume rising together', '🔔 Breakouts', ('breakouts',)),
    ('🎯', 'Live Calls', 'Real on-chain buys by verified caller wallets', '🔔 Live Calls', ('proven-caller-alerts',)),
    ('🐋', 'Ultimate Meme Intelligence', 'Our strictest research calls', '🔔 Ultimate Meme', ('ultimate-meme',)),
    ('🆕', 'New Launches & Graduations', 'New Pump.fun coins and the ones that just graduated', '🔔 Meme Alerts',
     ('new-launches', 'near-graduation', 'graduates')),
    ('🐦', 'Live X Feed', 'Posts from the crypto X accounts we follow', '🔔 X Feed', ('x-feed',)),
    ('📰', 'Breaking News & Narratives', 'Crypto headlines and themes picking up on X', '🔔 News', ('breaking-news', 'narrative-alerts')),
]
# The status boards the old dashboard script put into #dashboard-preview on Dec 21 (it matched any name with "dashboard").
MISPOSTED = ('Live dashboard', 'Kalshi picks · record', 'Biggest Kalshi buys', 'Smart money track record', 'Meme radar · paper results')


def _snowflake(n):
    return str((int(time.time() * 1000) - 1420070400000 << 22) + n)


def join_menu(board, chans, gid, roles=()):
    """(new onboarding body or None, [what changes], [roles to make]). Pure apart from new option ids."""
    from server_change import public_defaults
    by_name = {norm(c['name']): c for c in chans if c.get('type') in (0, 5)}
    missing = [n for n in DEFAULT_CHANNELS if n not in by_name] + [n for *_, chs in ALERTS for n in chs if n not in by_name]
    if missing:
        raise ValueError('channels not found: %s' % ', '.join('#' + n for n in missing))
    defaults, hidden = public_defaults(chans, gid, [by_name[n]['id'] for n in DEFAULT_CHANNELS])
    if hidden:
        raise ValueError('members cannot see %s, so it cannot be a starting channel' % ', '.join('#' + h for h in hidden))
    role_ids = {r['name']: r['id'] for r in roles}
    make = sorted({a[3] for a in ALERTS if a[3] not in role_ids})
    old = next((p for p in board.get('prompts') or []), {})
    old_opts = {o.get('title'): o for p in board.get('prompts') or [] for o in p.get('options') or []}
    opts = []
    for i, (emoji, title, desc, role, chs) in enumerate(ALERTS):
        o = old_opts.get(title) or {}
        opts.append({'id': o.get('id') or _snowflake(i + 1), 'title': title, 'description': desc, 'role_ids': [role_ids.get(role, role)],
                     'channel_ids': [by_name[n]['id'] for n in chs], 'emoji_id': None, 'emoji_name': emoji, 'emoji_animated': False})
    prompt = {'id': old.get('id') or _snowflake(0), 'type': 0, 'title': ALERTS_TITLE, 'single_select': False, 'required': False,
              'in_onboarding': True, 'options': opts}
    body = {'prompts': [prompt], 'default_channel_ids': defaults, 'enabled': True, 'mode': 0}
    have = [(p.get('title'), [(o.get('title'), o.get('description'), sorted(o.get('channel_ids') or []), (o.get('emoji') or {}).get('name'))
                               for o in p.get('options') or []], bool(p.get('required')), bool(p.get('single_select')))
            for p in board.get('prompts') or []]
    want = [(ALERTS_TITLE, [(o['title'], o['description'], sorted(o['channel_ids']), o['emoji_name']) for o in opts], False, False)]
    notes = []
    if set(defaults) != set(board.get('default_channel_ids') or []):
        notes.append('starting channels: %s' % ', '.join('#' + n for n in DEFAULT_CHANNELS))
    if have != want or make or any(o['role_ids'][0] not in [r for x in old_opts.values() for r in x.get('role_ids') or []] for o in opts):
        notes.append('join menu: "%s" with %d choices (%s)' % (ALERTS_TITLE, len(opts), ', '.join(a[1] for a in ALERTS)))
    notes += ['make the role %s (no permissions, mentionable)' % r for r in make]
    return (body if notes else None), notes, make


def launch(api, gid, chans, mode):
    """Join menu, default channels, server description, and the boards that were posted into #dashboard-preview by mistake."""
    roles_now = api('GET', '/guilds/%s/roles' % gid) or []
    body, notes, make = join_menu(api('GET', '/guilds/%s/onboarding' % gid), chans, gid, roles_now)
    if (api('GET', '/guilds/%s' % gid).get('description') or '') != DESCRIPTION:
        notes = notes + ['server description: "%s"' % DESCRIPTION]
        desc = True
    else:
        desc = False
    me, wrong = api('GET', '/users/@me')['id'], []
    prev = next((c for c in chans if c.get('type') == 0 and norm(c['name']) in ('dashboard', 'dashboard-preview')), None)
    if prev:
        wrong = [m for m in api('GET', '/channels/%s/messages?limit=50' % prev['id']) or []
                 if (m.get('author') or {}).get('id') == me and not m.get('pinned')
                 and any(t in (e.get('title') or '') for e in m.get('embeds') or [] for t in MISPOSTED)]
    if wrong:
        notes = notes + ['delete %d status boards our bot posted in #%s by mistake' % (len(wrong), prev['name'])]
    # Same name again changes nothing, but Discord refuses it when the role is above the bot: proves the bot can hand it out.
    prem = next((r for r in api('GET', '/guilds/%s/roles' % gid) if r['name'] == founders.PREMIUM), None)
    print('Plan:\n  ' + '\n  '.join(notes or ['nothing to change']))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    failed = 0
    if prem:
        try:
            api('PATCH', '/guilds/%s/roles/%s' % (gid, prem['id']), {'name': prem['name']})
            print('  the bot can hand out %s' % founders.PREMIUM)
        except RuntimeError as e:
            failed += 1
            print('  PROBLEM: the bot cannot manage %s (%s). Move the bot\'s role above it.' % (founders.PREMIUM, str(e)[:100]))
    for r in make:                                     # 🔔 alert roles first: the join menu points at them
        try:
            made = api('POST', '/guilds/%s/roles' % gid, {'name': r, 'permissions': '0', 'mentionable': True})
            for o in (body or {}).get('prompts', [{}])[0].get('options', []):
                o['role_ids'] = [made['id'] if x == r else x for x in o['role_ids']]
            print('  made the role %s' % r)
        except RuntimeError as e:
            failed += 1
            print('  FAILED making %s: %s' % (r, str(e)[:120]))
            body = None                                # never send a join menu that points at a missing role
    steps = ([('PUT', '/guilds/%s/onboarding' % gid, body)] if body else []) + ([('PATCH', '/guilds/%s' % gid, {'description': DESCRIPTION})] if desc else [])
    steps += [('DELETE', '/channels/%s/messages/%s' % (prev['id'], m['id']), None) for m in wrong]
    for s in steps:
        try:
            api(*s)
        except RuntimeError as e:
            failed += 1
            print('  FAILED %s %s: %s' % (s[0], s[1].split('/')[-1], str(e)[:200]))
    print('Done.' if not failed else '%d step(s) failed.' % failed)
    return 1 if failed else 0


def run(api, gid, chans, step, mode, only=None):
    if gid != GUILD or mode not in ('plan', 'apply'):
        print('Stopped: unexpected server or mode. Nothing was changed.')
        return 1
    try:
        if step == 'verify':
            return verify(api, gid)
        if only:
            if step not in ('layout', 'guides'):
                raise ValueError('channel names only work with layout and guides')
            return {'layout': layout, 'guides': guides}[step](api, gid, chans, mode, only=only)
        return {'launch': launch, 'layout': layout, 'guides': guides, 'finish': finish, 'announce': announce}[step](api, gid, chans, mode)
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
