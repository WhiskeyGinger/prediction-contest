"""🔐 Weekly permission audit (added 2026-12-17). Read-only: it never changes the server.

Started by the starter every Monday at about 7:52 AM Central (restore-check.yml, after the restore check). Posts one
report to #system-status (STATUS_WEBHOOK_URL):
  * 🔴 risky setups: a non-bot role with Administrator, @everyone with any moderator power, or a channel that gives
    @everyone a moderator power (mention @everyone, manage messages/channels/roles/webhooks);
  * 🟡 who holds power: every role with ban, kick, manage or admin rights (bot roles marked);
  * 🧯 drift: how many channel/role changes since the newest server backup (restore_check.py);
  * 💎 premium readiness: Whop's bot installed, a premium role, and the Whop role above it (Whop can only give
    roles that sit below its own).
"""
import glob
import json
import os
import sys
import urllib.request

import restore_check

POWERS = [(3, 'Administrator'), (5, 'Manage Server'), (28, 'Manage Roles'), (4, 'Manage Channels'),
          (29, 'Manage Webhooks'), (2, 'Ban'), (1, 'Kick'), (13, 'Manage Messages'), (17, 'Mention @everyone')]
EVERYONE_BAD = (1 << 3) | (1 << 5) | (1 << 28) | (1 << 4) | (1 << 29) | (1 << 2) | (1 << 1) | (1 << 13) | (1 << 17)
PREMIUM_WORDS = ('premium', 'elite', 'vip', 'member+', '💎')


def powers(bits):
    return [name for b, name in POWERS if int(bits) & (1 << b)]


def audit(roles, chans, gid):
    red, power = [], []
    for r in sorted(roles, key=lambda r: -r.get('position', 0)):
        p = powers(r['permissions'])
        if r['id'] == gid:
            if int(r['permissions']) & EVERYONE_BAD:
                red.append('@everyone can ' + ', '.join(powers(int(r['permissions']) & EVERYONE_BAD)))
            continue
        bot = bool((r.get('tags') or {}).get('bot_id'))
        if 'Administrator' in p and not bot:
            red.append('role **%s** has Administrator' % r['name'])
        if p:
            power.append('%s%s: %s' % (r['name'], ' (bot)' if bot else '', ', '.join(p[:4]) + ('…' if len(p) > 4 else '')))
    for c in chans:
        for o in c.get('permission_overwrites') or []:
            if o['id'] == gid and int(o['allow']) & EVERYONE_BAD:
                red.append('#%s lets @everyone %s' % (c['name'], ', '.join(powers(int(o['allow']) & EVERYONE_BAD))))
    return red, power


def premium(roles):
    whop = next((r for r in roles if (r.get('tags') or {}).get('bot_id') and 'whop' in r['name'].lower()), None)
    paid = [r for r in roles if any(w in r['name'].lower() for w in PREMIUM_WORDS) and not (r.get('tags') or {}).get('bot_id')]
    if not whop:
        return 'off', "Whop's bot isn't in the server yet: connect it from your Whop dashboard (Apps > Discord) when premium launches"
    if not paid:
        return 'warn', 'Whop bot is in; no premium role yet (e.g. 💎 Premium) for it to give'
    low = [r['name'] for r in paid if r.get('position', 0) >= whop.get('position', 0)]
    if low:
        return 'bad', 'Whop can\'t give %s: drag the Whop Bot role above it in Server Settings > Roles' % ', '.join(low)
    return 'ok', 'Whop bot can give %s' % ', '.join(r['name'] for r in paid)


def report(red, power, drift, prem):
    icon = {'ok': '🟢', 'warn': '🟡', 'bad': '🔴', 'off': '⚪'}
    lines = ['**🔴 Needs a look**\n' + '\n'.join('• ' + x for x in red) if red else '🟢 No risky permissions found.']
    lines.append('**🛡️ Who has moderator power**\n' + ('\n'.join('• ' + x for x in power[:15]) or '• nobody'))
    lines.append('**🧯 Since the last backup:** ' + drift)
    lines.append('**💎 Premium readiness:** %s %s' % (icon[prem[0]], prem[1]))
    return {'username': 'Odds & Ends | System Status', 'allowed_mentions': {'parse': []},
            'embeds': [{'title': '🔐 Weekly permission audit', 'description': '\n\n'.join(lines)[:4000],
                        'color': 15158332 if red or prem[0] == 'bad' else 3066993,
                        'footer': {'text': 'Read-only · runs every Monday morning'}}]}


def post(url, body):
    req = urllib.request.Request(url.split('?')[0] + '?wait=true', method='POST', data=json.dumps(body).encode(),
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'OddsAndEnds-audit'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status


def main(env=os.environ, api=None, send=post):
    from layout import Discord
    api = api or Discord(env['DISCORD_BOT_TOKEN'])
    gid = api('GET', '/users/@me/guilds')[0]['id']
    roles, chans = api('GET', '/guilds/%s/roles' % gid), api('GET', '/guilds/%s/channels' % gid)
    red, power = audit(roles, chans, gid)
    path, snap = restore_check.newest(glob.glob(env.get('SNAP_DIR', 'snapshots') + '/snapshot-*.json'))
    if snap:
        steps = [s for s in restore_check.diff(snap, chans, roles) if s[0] != 'new-since-backup']
        drift = ('no changes' if not steps else '%d change%s (%s): if you didn\'t make them, ask Whisk3y to put them back'
                 % (len(steps), '' if len(steps) == 1 else 's', ', '.join(sorted({s[0] for s in steps}))))
    else:
        drift = 'no restorable backup found'
    body = report(red, power, drift, premium(roles))
    # This repo's logs are public: print counts only, never role or channel names.
    print('permission audit: %d risky, %d roles with power, premium %s' % (len(red), len(power), body and premium(roles)[0]))
    if env.get('STATUS_WEBHOOK_URL'):
        send(env['STATUS_WEBHOOK_URL'], body)
    else:
        print('STATUS_WEBHOOK_URL is missing: report not posted.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
