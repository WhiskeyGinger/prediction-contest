"""🛠️ General server changes done by the bot (Server change workflow, run by hand or by Claude).

ACTION=delete    CHANNELS="weather-v2, weather-v3"   delete those text channels
ACTION=rename    CHANNELS="old-name"  NEW_NAME="🧪-new-name"   rename one channel
ACTION=topic     CHANNELS="name"  TEXT="..."   set a channel's topic
mode=plan (default) prints what would change; mode=apply does it. Names are matched without their emoji prefix
('weather-v3' matches '🌡️-weather-v3'), and a name also matches a longer one that starts with it plus '-'
('weather-v2' matches '🌡️-weather-v2-the-old-weather-rules…'). A name that matches 0 or 2+ channels stops the run before
anything changes, and the core public channels (CORE) can never be deleted. Private channels need the bot to have
Administrator.
"""
import os
import sys

from health import norm_channel
from layout import Discord

CORE = {'welcome', 'rules', 'dashboard', 'updates', 'weekly-recap', 'kalshi-picks', 'whale-buys', 'paper-trades',
        'daily-summary', 'insider-buys', 'congress-trades', 'crunch-time', 'live-scores', 'pickem-contest', 'free-games',
        'lottery-value', 'graduates', 'rug-wallets', 'smart-money', 'general-chat', 'pick-talk', 'wins-and-losses', 'suggestions', 'off-topic'}
TEXT, VOICE, FORUM = 0, 2, 15


def matches(chans, key):
    key = norm_channel(key)
    exact = [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']) == key]
    return exact or [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']).startswith(key + '-')]


def plan(chans, action, names, new_name='', text=''):
    """[(verb, channel, detail)] or raise ValueError with a plain reason."""
    if action not in ('delete', 'rename', 'topic'):
        raise ValueError('unknown action %r (use delete, rename or topic)' % action)
    if not names:
        raise ValueError('no channel names given')
    if action in ('rename', 'topic') and len(names) != 1:
        raise ValueError('%s takes exactly one channel' % action)
    if action == 'rename' and not new_name:
        raise ValueError('rename needs NEW_NAME')
    steps = []
    for n in names:
        m = matches(chans, n)
        if not m:
            raise ValueError('no channel matches %r' % n)
        if len(m) > 1:
            raise ValueError('%r matches %d channels (%s); use the full name' % (n, len(m), ', '.join(c['name'] for c in m)))
        c = m[0]
        if action == 'delete' and norm_channel(c['name']) in CORE:
            raise ValueError('#%s is a core channel and is never deleted by this workflow' % c['name'])
        steps.append((action, c, new_name if action == 'rename' else text))
    return steps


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
    try:
        steps = plan(chans, action, names, env.get('NEW_NAME', '').strip(), env.get('TEXT', ''))
    except ValueError as e:
        print('Stopped: %s. Nothing was changed.' % e)
        return 1
    print('Plan:')
    for verb, c, detail in steps:
        print('  %s #%s%s' % (verb, c['name'], (' → %s' % detail) if detail else ''))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for verb, c, detail in steps:
        if verb == 'delete':
            api('DELETE', '/channels/%s' % c['id'])
        elif verb == 'rename':
            api('PATCH', '/channels/%s' % c['id'], {'name': detail})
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
