"""🛠️ General server changes done by the bot (Server change workflow, run by hand or by Claude).

ACTION=delete    CHANNELS="weather-v2, weather-v3"   delete those text channels
ACTION=rename    CHANNELS="old-name"  NEW_NAME="🧪-new-name"   rename one channel
ACTION=topic     CHANNELS="name"  TEXT="..."   set a channel's topic
ACTION=invites  let members (@everyone) create invite links (needed for invite rewards).
ACTION=protect  set up Discord's AutoMod rules (protect.py): scams, spam, mention raids, slurs; alerts in #mod-log.
ACTION=join-option  CHANNELS="graduates"  NEW_NAME="🐸 Meme coin alerts"  ROLE="Meme Alerts"  TEXT="description"
                 add an option to the join menu (Onboarding question "What are you here for?"): picking it gives ROLE
                 and shows the channel. Skipped if an option already gives that role. Needs the bot's Manage Server.
ACTION=pin       CHANNELS="speed-check"  NEW_NAME="title"  TEXT="message"   post a bot message (an embed) in one channel and
                 pin it. Rerun with the same title: the pinned message is edited in place instead of posting a new one.
                 TEXT may use \\n for new lines. Needs the bot's Send Messages + Pin Messages (or Manage Messages) there.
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

from health import norm_channel
from layout import Discord

CORE = {'welcome', 'rules', 'dashboard', 'updates', 'weekly-recap', 'kalshi-picks', 'whale-buys', 'paper-trades',
        'daily-summary', 'insider-buys', 'congress-trades', 'crunch-time', 'live-scores', 'pickem-contest', 'free-games',
        'lottery-value', 'graduates', 'rug-wallets', 'smart-money', 'proven-creators', 'general-chat', 'pick-talk', 'wins-and-losses', 'suggestions', 'off-topic', 'support', 'ask-whisk3y', 'league', 'learn'}
TEXT, VOICE, FORUM = 0, 2, 15


def matches(chans, key):
    key = norm_channel(key)
    exact = [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']) == key]
    return exact or [c for c in chans if c.get('type') in (TEXT, VOICE, FORUM) and norm_channel(c['name']).startswith(key + '-')]


def plan(chans, action, names, new_name='', text=''):
    """[(verb, channel, detail)] or raise ValueError with a plain reason."""
    if action not in ('delete', 'rename', 'topic', 'join-option', 'pin'):
        raise ValueError('unknown action %r (use delete, rename, topic, join-option or pin)' % action)
    if not names:
        raise ValueError('no channel names given')
    if action in ('rename', 'topic', 'join-option', 'pin') and len(names) != 1:
        raise ValueError('%s takes exactly one channel' % action)
    if action in ('rename', 'join-option') and not new_name:
        raise ValueError('%s needs NEW_NAME' % action)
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
        steps.append((action, c, new_name if action in ('rename', 'join-option') else text))
    return steps


def role_key(name):
    return re.sub(r'[^a-z0-9]', '', str(name or '').lower())


def split_emoji(title):
    """'🐸 Meme coin alerts' -> ('🐸', 'Meme coin alerts')."""
    head, _, rest = title.strip().partition(' ')
    return (head, rest.strip()) if rest and not re.search(r'[A-Za-z0-9]', head) else (None, title.strip())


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
        body, msg = join_option(board, api('GET', '/guilds/%s/roles' % gid), steps[0][1], steps[0][2],
                                env.get('ROLE', ''), env.get('TEXT', ''), env.get('PROMPT') or 'What are you here for?')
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
