"""👋 Welcome cards: a branded picture card in #welcome for each new member (checked hourly, after the dashboard).

Needs the bot's **Server Members Intent** (Discord Developer Portal → your app → Bot → Privileged Gateway Intents) so
it can list who joined; without it Discord answers 403 and this step just prints a note. The first run only sets a
starting point, so nobody who joined before is welcomed twice. Up to 5 cards per hour; more joiners share one message.
"""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import cardkit
from dashboard import Bot, channels
from health import Http, stamp

STATE = Path('.state/welcome.json')
MAX_CARDS = 5


def card(name, number):
    return cardkit.standard('WELCOME', 'NEW MEMBER #%s' % format(number, ','), 'Welcome, %s.' % name[:18],
                            'Start with the pinned guide in this channel.',
                            [('YOU ARE', '#%s' % format(number, ','), ''), ('ALERTS', '24/7', ''), ('COST', 'FREE', '')],
                            pill='NEW', foot_left='Odds & Ends · markets, money, sports, freebies')


def new_members(members, since):
    out = [m for m in members if not m.get('user', {}).get('bot') and m.get('joined_at') and stamp(m['joined_at']) > since]
    return sorted(out, key=lambda m: m['joined_at'])


def display(m):
    u = m.get('user', {})
    return m.get('nick') or u.get('global_name') or u.get('username') or 'friend'


def main(now=None, env=os.environ, http=None, state_path=STATE, render=None, send=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    token = env.get('DISCORD_BOT_TOKEN', '')
    if not token:
        print('welcome: no bot token'); return 0
    http = http or Http(env.get('STARTER_TOKEN', ''))
    bot = Bot(http, token)
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    s, guilds = bot('GET', '/users/@me/guilds')
    if s != 200 or not guilds:
        print('welcome: Discord said', s); return 0
    gid = guilds[0]['id']
    s, members = bot('GET', '/guilds/%s/members?limit=1000' % gid)
    if s == 403:
        print('welcome: turn on Server Members Intent for the bot (Developer Portal → Bot) to send welcome cards.'); return 0
    if s != 200:
        print('welcome: Discord said', s); return 0
    since = stamp(state['since']) if state.get('since') else None
    if since is None:
        state['since'] = now.isoformat(); _save(state, state_path)
        print('welcome: starting point set; new members from now on get a card'); return 0
    fresh = new_members(members, since)
    target = channels(bot).get('welcome')
    if fresh and target:
        _, g = bot('GET', '/guilds/%s?with_counts=true' % gid)
        total = (g or {}).get('approximate_member_count') or len([m for m in members if not m.get('user', {}).get('bot')])
        first_no = total - len(fresh) + 1
        render = render or cardkit.render
        send = send or (lambda body, files: _upload(token, target, body, files))
        for i, m in enumerate(fresh[:MAX_CARDS]):
            no = first_no + i
            body = {'content': '👋 Welcome <@%s>!' % m['user']['id'], 'allowed_mentions': {'users': [m['user']['id']]},
                    'embeds': [{'color': 0xF2C230, 'image': {'url': 'attachment://welcome-%s.png' % no}}]}
            png = render(card(display(m), no), 'welcome-%s.png' % no)
            if png:
                send(body, [('welcome-%s.png' % no, png)])
            else:
                bot('POST', '/channels/%s/messages' % target, {'content': body['content'] + ' Start with the pinned guide above.',
                                                                'allowed_mentions': body['allowed_mentions']})
        rest = fresh[MAX_CARDS:]
        if rest:
            bot('POST', '/channels/%s/messages' % target, {'content': '👋 Also welcome ' + ', '.join('<@%s>' % m['user']['id'] for m in rest[:40]),
                                                            'allowed_mentions': {'users': [m['user']['id'] for m in rest[:40]]}})
    if fresh:
        state['since'] = fresh[-1]['joined_at']
    print('welcome: %d new member(s)%s' % (len(fresh), '' if target or not fresh else ' but no #welcome channel'))
    _save(state, state_path)
    return 0


def _upload(token, channel, body, files):
    import urllib.request
    data, ctype = cardkit.multipart(body, files)
    req = urllib.request.Request('https://discord.com/api/v10/channels/%s/messages' % channel, data=data, method='POST',
                                 headers={'Authorization': 'Bot ' + token, 'Content-Type': ctype, 'User-Agent': 'OddsAndEnds-welcome'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status
    except Exception as e:
        print('welcome card not sent:', str(e)[:120])


def _save(state, path):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(state))


if __name__ == '__main__':
    sys.exit(main())
