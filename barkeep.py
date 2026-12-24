"""🥃 Barkeep: the server agent's own identity (owner, 2026-12-23: "something else so people know it's not me, make it a mod").

Run at the start of every whisk3y_bot.py session; each step changes something only when it isn't right yet:
  * nickname: the Whisk3y bot shows as Barkeep (variable AGENT_NAME for another name). The owner's own dashboard posts stay "Whisk3y";
  * picture (assets/barkeep-avatar.png): set once, together with the nickname;
  * "Moderator" role, shown separately in the member list, given to Barkeep. It carries NO powers: Barkeep's server work goes
    through the Odds & Ends bot;
  * "Barkeep tools" role for the scanner bot (the dashboard's agent reads the chats with it): Manage Messages and Timeout only.
    Bans go through the Odds & Ends bot, so the anti-nuke guard keeps watching the scanner bot;
  * the scanner bot may read and write in the private #whisk3y and #mod-log channels.
"""
import base64
import os

from health import norm_channel

SCANNER_BOT = '1581237807731581030'            # "Whisk3y Intelligence" (whisk3y_layout.BOTS): the bot behind the dashboard
NAME = 'Barkeep'
AVATAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'barkeep-avatar.png')
MOD = {'name': 'Moderator', 'permissions': '0', 'color': 0xD4A017, 'hoist': True, 'mentionable': False}
TOOLS = {'name': 'Barkeep tools', 'permissions': str((1 << 13) | (1 << 40)), 'color': 0, 'hoist': False, 'mentionable': False}
TALK = (1 << 10) | (1 << 11) | (1 << 14) | (1 << 16)


def name(env):
    return ' '.join((env.get('AGENT_NAME') or '').split())[:32] or NAME


def top(roles, member):
    return max([r['position'] for r in roles if r['id'] in (member.get('roles') or [])] + [0])


def setup(main, api, gid, me, chans, env, log=print):
    def step(what, fn):
        try:
            if fn():
                log('Barkeep: ' + what)
        except RuntimeError as e:
            log('Barkeep: could not do "%s": %s' % (what, str(e)[:120]))

    def nickname():
        if main('GET', '/guilds/%s/members/%s' % (gid, me)).get('nick') == name(env):
            return False                          # the nickname also marks the picture as done
        # The Odds & Ends bot sets it: the Whisk3y bot may not rename itself. A refusal stops here, so the picture is never sent again and again.
        main('PATCH', '/guilds/%s/members/%s' % (gid, me), {'nick': name(env)})
        try:
            with open(AVATAR, 'rb') as f:
                api('PATCH', '/users/@me', {'avatar': 'data:image/png;base64,' + base64.b64encode(f.read()).decode()})
        except (RuntimeError, OSError) as e:
            log('Barkeep: picture not set: %s' % type(e).__name__)
        return True

    def give(spec, uid, lift=False):
        def run():
            roles = main('GET', '/guilds/%s/roles' % gid) or []
            role = next((r for r in roles if r['name'] == spec['name'] and not r.get('managed')), None)
            member = main('GET', '/guilds/%s/members/%s' % (gid, uid))
            if role and int(role.get('permissions') or 0) != int(spec['permissions']):
                raise RuntimeError('a role named %s with other powers exists; left alone' % spec['name'])
            changed = not role
            role = role or main('POST', '/guilds/%s/roles' % gid, dict(spec))
            if role['id'] not in (member.get('roles') or []):
                main('PUT', '/guilds/%s/members/%s/roles/%s' % (gid, uid, role['id']))
                changed = True
            if lift:                              # a timeout only works on members whose highest role sits below this one
                mine = top(roles, main('GET', '/guilds/%s/members/%s' % (gid, main('GET', '/users/@me')['id'])))
                staff = (1 << 3) | (1 << 5) | (1 << 28) | (1 << 2) | (1 << 1)
                others = [r['position'] for r in roles if r['id'] != role['id'] and not r.get('managed')
                          and r['position'] < mine and not int(r.get('permissions') or 0) & staff]
                if others and role.get('position', 1) < max(others):
                    main('PATCH', '/guilds/%s/roles' % gid, [{'id': role['id'], 'position': max(others)}])
                    changed = True
            return changed
        return run

    def door(key):
        def run():
            c = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == key), None)
            if not c:
                return False
            o = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == SCANNER_BOT), None)
            if o and int(o.get('allow') or 0) & TALK == TALK:
                return False
            main('PUT', '/channels/%s/permissions/%s' % (c['id'], SCANNER_BOT), {'type': 1, 'allow': str(TALK), 'deny': '0'})
            return True
        return run
    step('nickname set', nickname)
    step('Moderator role given', give(MOD, me))
    step('tools given to the dashboard bot', give(TOOLS, SCANNER_BOT, lift=True))
    step('dashboard bot let into #whisk3y', door('whisk3y'))
    step('dashboard bot let into #mod-log', door('mod-log'))
