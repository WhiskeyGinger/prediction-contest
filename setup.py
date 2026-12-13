"""✨ One-time Odds & Ends "first impression" setup (Server setup workflow, run by hand).

mode=plan (default): show what would be done, change nothing.
mode=apply: 1) upload the house emoji pack (brand/emoji, skips names that already exist),
            2) let the bot post in #welcome (adds a permission line for the bot's role there),
            3) post the pinned 👋 Start here guide in #welcome (edits it in place if it's already there).
Apply needs the bot to have Administrator for about a minute (emoji upload, channel permission and pinning each need
a different permission otherwise); turn it off again after. Safe to rerun: done steps are skipped or updated.
"""
import base64
import json
import os
import sys
from pathlib import Path

import cardkit
from layout import Discord
from health import norm_channel

EMOJI_DIR = Path(__file__).parent / 'brand' / 'emoji'
GUIDE_TITLE = '👋 Start here · Odds & Ends'
VIEW, SEND, EMBED, ATTACH, HISTORY = 1 << 10, 1 << 11, 1 << 14, 1 << 15, 1 << 16
GOLD = 0xF2C230
EMOJI_LEGEND = [('oe_win', 'won'), ('oe_loss', 'lost'), ('oe_buy', 'buy / up'), ('oe_sell', 'sell / down'),
                ('oe_whale', 'big buyer'), ('oe_paper', 'paper-tracked'), ('oe_hot', 'hot streak')]


def emoji_files():
    return sorted(EMOJI_DIR.glob('oe_*.png'))


def chan(chans, key):
    return next((c['id'] for c in chans if c.get('type') == 0 and norm_channel(c['name']) == key), None)


def guide(chans, emoji_ids):
    m = lambda key: '<#%s>' % chan(chans, key) if chan(chans, key) else '#' + key
    e = lambda name: '<:%s:%s>' % (name, emoji_ids[name]) if name in emoji_ids else ''
    legend = '  '.join('%s %s' % (e(n), what) for n, what in EMOJI_LEGEND if n in emoji_ids)
    fields = [
        {'name': '📊 Start with the dashboard', 'value': '%s shows every scanner\'s status and honest track record, updated hourly.' % m('dashboard')},
        {'name': '📈 Kalshi', 'value': '%s picks when Kalshi\'s price is off from the sharpest sportsbook · %s $5K+ bets as they happen · %s every paper trade · %s daily wrap-up'
                                      % (m('kalshi-picks'), m('whale-buys'), m('paper-trades'), m('daily-summary'))},
        {'name': '💼 Smart money', 'value': '%s company insiders buying their own stock · %s stock trades by members of Congress'
                                            % (m('insider-buys'), m('congress-trades'))},
        {'name': '🏈 Sports', 'value': '%s close games late · %s live scores · %s weekly NFL polls: winners get the 🏆 Champ role, the season top 3 get gold, silver and bronze names'
                                       % (m('crunch-time'), m('live-scores'), m('pickem-contest'))},
        {'name': '🎁 Freebies', 'value': '%s games free to keep · %s when a lottery ticket is actually worth more than it costs'
                                         % (m('free-games'), m('lottery-value'))},
        {'name': '💬 Hang out', 'value': '%s · %s · %s · %s'
                                         % ((m('general') if m('general') != '#general' else m('general-chat')), m('pick-talk'), m('wins-and-losses'), m('suggestions'))},
        {'name': '🔔 Choose your pings', 'value': 'Server name at the top → **Channels & Roles** to pick which alerts notify you.'},
    ]
    if legend:
        fields.append({'name': 'Reading an alert', 'value': legend})
    return {'embeds': [{'title': GUIDE_TITLE, 'color': GOLD, 'image': {'url': 'attachment://welcome.png'},
                        'description': 'Free, automated alerts on markets, money and sports, running around the clock. '
                                       'Every pick is **paper-tracked**, so the record you see is the real one, wins and losses.',
                        'fields': fields,
                        'footer': {'text': 'Paper-tracked · Not financial advice · Not a guarantee'}}],
            'allowed_mentions': {'parse': []}}


def hero_card():
    return cardkit.standard('WELCOME', 'MARKETS · MONEY · SPORTS · FREEBIES', 'Welcome in.',
                            'Automated alerts with an honest, public track record.',
                            [('ALERTS', '24/7', ''), ('SCANNERS', '11', ''), ('COST', 'FREE', '')],
                            pill='START HERE', foot_left='Paper-tracked · Not a guarantee')


def upload_files(token, path, payload, files):
    import urllib.request
    data, ctype = cardkit.multipart(payload, files)
    req = urllib.request.Request('https://discord.com/api/v10' + path, data=data, method=path.count('/messages/') and 'PATCH' or 'POST',
                                 headers={'Authorization': 'Bot ' + token, 'Content-Type': ctype, 'User-Agent': 'OddsAndEnds-setup'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b'{}')


def main(env=os.environ, api=None, upload=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    mode = (env.get('MODE') or 'plan').lower()
    if not token:
        print('DISCORD_BOT_TOKEN is missing.'); return 1
    api = api or Discord(token)
    gid = api('GET', '/users/@me/guilds')[0]['id']
    chans = api('GET', '/guilds/%s/channels' % gid)
    welcome = chan(chans, 'welcome')
    existing = {e['name']: e['id'] for e in api('GET', '/guilds/%s/emojis' % gid)}
    todo = [p for p in emoji_files() if p.stem not in existing]
    me = api('GET', '/users/@me')
    pins = api('GET', '/channels/%s/pins' % welcome) if welcome else []
    old = next((p for p in pins if p.get('author', {}).get('id') == me['id'] and any(
        (e.get('title') or '') == GUIDE_TITLE for e in p.get('embeds', []))), None)
    print('Plan:')
    print('  emoji pack: %d to upload (%s), %d already there' % (len(todo), ', '.join(p.stem for p in todo) or '-', len(emoji_files()) - len(todo)))
    print('  #welcome: %s' % ('found' if welcome else 'NOT FOUND (nothing to post into)'))
    print('  start-here guide: %s' % ('update the pinned guide' if old else 'post and pin it'))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply (give the bot Administrator for a minute first).'); return 0
    for p in todo:
        img = 'data:image/png;base64,' + base64.b64encode(p.read_bytes()).decode()
        e = api('POST', '/guilds/%s/emojis' % gid, {'name': p.stem, 'image': img, 'roles': []})
        existing[p.stem] = e['id']; print('emoji added:', p.stem)
    if not welcome:
        print('No #welcome channel; stopping before the guide.'); return 1
    member = api('GET', '/guilds/%s/members/%s' % (gid, me['id']))
    roles = {r['id']: r for r in api('GET', '/guilds/%s/roles' % gid)}
    bot_role = next((rid for rid in member.get('roles', []) if roles.get(rid, {}).get('managed')), None)
    if bot_role:
        api('PUT', '/channels/%s/permissions/%s' % (welcome, bot_role),
            {'type': 0, 'allow': str(VIEW | SEND | EMBED | ATTACH | HISTORY), 'deny': '0'})
        print('bot can now post in #welcome (welcome cards and the guide)')
    payload = guide(chans, existing)
    png = cardkit.render(hero_card(), 'welcome.png')
    files = [('welcome.png', png)] if png else []
    if not files:
        payload['embeds'][0].pop('image', None)
    send = upload or (lambda path, body, fs: upload_files(token, path, body, fs) if fs else
                      api('PATCH' if '/messages/' in path else 'POST', path, body))
    if old:
        send('/channels/%s/messages/%s' % (welcome, old['id']), dict(payload, attachments=[]), files)
        print('start-here guide updated')
    else:
        msg = send('/channels/%s/messages' % welcome, payload, files)
        api('PUT', '/channels/%s/pins/%s' % (welcome, msg['id']))
        print('start-here guide posted and pinned')
    print('\nDone. You can turn Administrator off again for the bot.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Run again after fixing it; finished steps are skipped.' % e)
        sys.exit(1)
