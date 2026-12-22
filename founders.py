"""⭐ Founding Members (owner, 2026-12-21): premium is free for everyone who joins until the owner starts charging; they keep it.

The switch is founders.json: "open": true = every member gets Premium Member + Founding Member; false = nobody new gets them,
founders keep theirs. Runs inside the community kit's member check (about every 2 minutes).
  * Brand-new Discord accounts wait until the 🌱 Newcomer gate lifts (24 h), so a raid can't fill the list.
  * A founder who leaves keeps the spot for rejoin_days and gets the roles back on return.
  * Roles are given once. If the owner takes one away by hand, the bot does not put it back.
Never touches channels or permissions, and stops if Premium Member has any server-wide permission.
"""
import json
import os

DAY = 86_400_000
PREMIUM, FOUNDER = 'Premium Member', 'Founding Member'
COLOR = 0xD6A54C
PER_TICK = 10
FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'founders.json')
TITLE = 'Premium is free while we are in early access'
ANNOUNCEMENT = (
    'Every premium channel is now open to every member, at no cost.\n\n'
    '**Join now and you keep it.** We will start charging for premium one day. Everyone who is a member before that day becomes a '
    '**Founding Member** and keeps today\'s premium channels, plus the web dashboard when member sign-in opens, for free.\n\n'
    '**Good to know**\n• The bot gives you both roles by itself, usually within 15 minutes. New Discord accounts wait about a day.\n'
    '• We will announce the start date at least 14 days ahead.\n• Founder spots can close at any time.\n'
    '• If you leave, your spot is held for 30 days.\n• New products we add later may be separate.\n\n'
    '*Everything here is research, not financial advice. Most meme coins go to zero, and signals do not guarantee profits.*')
UPGRADE = (
    '**Premium is free right now.** Every member has it during early access.\n\n'
    '**What it includes**\n• Live signals: volume spikes, breakouts, proven caller alerts, ultimate meme, top ranked tokens, rising stars\n'
    '• On-chain intelligence: smart money, wallet confluence, proven creators, risk alerts\n• Premium chat\n'
    '• The web dashboard: sign in with Discord. See {#dashboard-preview}\n\n'
    '**Founding Members**\nEveryone who joins before we start charging keeps all of this for free. Details are in {#announcements}.\n\n'
    'Don\'t see the premium channels after 15 minutes? Tap the server name at the top and turn on **Show All Channels**. New Discord accounts wait about a day. Still nothing? Ask in {#support}.\n\n'
    '*Trading involves risk. Signals do not guarantee profits. Automated Pump Calls are paused.*')


def settings(path=FILE):
    """Anything unreadable counts as closed: a broken file must never hand out premium."""
    try:
        with open(path) as f:
            d = json.load(f)
        days = d.get('rejoin_days', 30)
        return {'open': d.get('open') is True, 'rejoin_days': days if isinstance(days, int) and 0 <= days <= 365 else 30}
    except (OSError, ValueError, AttributeError):
        return {'open': False, 'rejoin_days': 30}


def plan(members, saved, now, cfg, owner=None, gated=(), complete=True):
    """(new saved dict, [user ids to give the roles]). saved: {id: {'at': ms, 'given': bool, 'left': ms or None}}. Pure."""
    out = {k: dict(v) for k, v in saved.items()}
    here = {m['user']['id'] for m in members if m.get('user') and not m['user'].get('bot')} - {owner}
    for uid in sorted(here, key=lambda u: (len(u), u)):
        f = out.get(uid)
        if f and f.get('left'):
            if now - f['left'] <= cfg['rejoin_days'] * DAY:
                f.update(left=None, given=False)
            else:
                del out[uid]
                f = None
        if not f and cfg['open'] and uid not in gated:
            out[uid] = {'at': now, 'given': False, 'left': None}
    if complete:
        for uid, f in out.items():
            if uid not in here and not f.get('left'):
                f['left'] = now
    return out, [u for u in sorted(out, key=lambda u: (out[u]['at'], len(u), u)) if u in here and not out[u]['given']][:PER_TICK]


def roles(main, gid):
    """(premium id, founder id). The founder role is made when missing; Premium Member must already exist and be powerless."""
    rs = main('GET', '/guilds/%s/roles' % gid) or []
    prem = [r for r in rs if r['name'] == PREMIUM]
    if len(prem) != 1 or prem[0].get('managed') or int(prem[0].get('permissions') or 0):
        raise RuntimeError('the %s role is missing, doubled or has server permissions' % PREMIUM)
    f = [r for r in rs if r['name'] == FOUNDER]
    if len(f) > 1 or (f and int(f[0].get('permissions') or 0)):
        raise RuntimeError('the %s role is doubled or has server permissions' % FOUNDER)
    return prem[0]['id'], (f[0] if f else main('POST', '/guilds/%s/roles' % gid, {
        'name': FOUNDER, 'permissions': '0', 'color': COLOR, 'hoist': True, 'mentionable': False}))['id']


def sync(main, gid, members, state, now, owner=None, cfg=None, log=print):
    """One check. Returns mod-log lines."""
    cfg = cfg or settings()
    saved = state.get('founders') or {}
    if not cfg['open'] and not saved:
        return []
    complete = len(members) < 1000                       # a full page may hide members: then nobody is marked as gone
    gated = set(((state.get('guard') or {}).get('newcomers')) or {})
    new, give = plan(members, saved, now, cfg, owner, gated, complete)
    state['founders'] = new
    if not give:
        return []
    prem, founder = roles(main, gid)
    names = {m['user']['id']: m['user'].get('global_name') or m['user'].get('username') for m in members if m.get('user')}
    lines = []
    for uid in give:
        try:
            for rid in (prem, founder):
                main('PUT', '/guilds/%s/members/%s/roles/%s' % (gid, uid, rid))
        except RuntimeError as e:
            log('founder role failed: %s' % str(e)[:100])   # not marked as given: tried again next time
            continue
        new[uid]['given'] = True
        lines.append('⭐ **%s** is a Founding Member (free premium)' % names.get(uid, 'A member'))
    return lines
