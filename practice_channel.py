"""🧪 Make a private Kalshi practice-test channel and its webhook (Practice channel workflow, run by hand).

mode=plan (default): show what would be done, change nothing.
mode=apply: 1) create the channel (e.g. ⭐-favorite-orders) right under an existing practice channel (LIKE, default
            resting-orders), copying its category and permissions, so it is private in exactly the same way,
            2) add a webhook to it (or reuse the one already there),
            3) DM the webhook link to the owner (vars.STATUS_PING_USER_ID, else the server owner) with the GitHub secret name to save it under.
The link is never printed in the log. Practice channels are private, so the bot can only see them with
Administrator: turn it on for a minute, run apply, turn it off. Safe to rerun: an existing channel or webhook is reused.
"""
import os
import sys

from health import norm_channel
from layout import Discord

ADMIN = 1 << 3
WEBHOOK_NAME = 'Odds & Ends · Practice'


def find(chans, key):
    return next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == key), None)


def channel_name(like, key, emoji):
    """Keep the server's naming style: '🪤┃resting-orders' -> '⭐┃favorite-orders', '🪤-resting-orders' -> '⭐-favorite-orders'."""
    if not emoji: return key
    if '┃' in like['name']: return '%s┃%s' % (emoji, key)
    return '%s-%s' % (emoji, key) if not like['name'][:1].isalnum() else key


def dm_text(name, url, secret, repo):
    return ('🧪 **#%s is ready.** Save this webhook link as a GitHub secret so the practice test can post there:\n\n'
            '1. GitHub → **%s** → Settings → Secrets and variables → Actions → **New repository secret**\n'
            '2. Name: `%s`\n3. Secret: the link below\n\n%s\n\n'
            '_Anyone with this link can post in the channel, so don\'t share it. Delete this DM after saving it._'
            % (name, repo, secret, url))


def main(env=os.environ, api=None):
    token = env.get('DISCORD_BOT_TOKEN', '')
    mode = (env.get('MODE') or 'plan').lower()
    key = norm_channel(env.get('CHANNEL') or 'favorite-orders')
    like_key = norm_channel(env.get('LIKE') or 'resting-orders')
    secret = env.get('SECRET') or 'DISCORD_TEST_FAVORITE_WEBHOOK'
    owner = env.get('OWNER_ID', '')
    if not token:
        print('DISCORD_BOT_TOKEN is missing.')
        return 1
    api = api or Discord(token)
    guilds = api('GET', '/users/@me/guilds')
    gid, chans = guilds[0]['id'], None
    for g in guilds:                                   # the Odds & Ends server is the one with #kalshi-picks
        cs = api('GET', '/guilds/%s/channels' % g['id'])
        if find(cs, 'kalshi-picks') or chans is None:
            gid, chans = g['id'], cs
        if find(cs, 'kalshi-picks'):
            break
    like = find(chans, like_key) or find(chans, 'test-' + like_key)
    if not like:
        names = sorted(c['name'] for c in chans if c.get('type') == 0)
        print('Can\'t find #%s to copy. Text channels the bot sees (%d): %s. Nothing was changed.'
              % (like_key, len(names), ', '.join(names)))
        return 1
    if norm_channel(like['name']) != like_key:
        print('#%s not found; copying the privacy of #%s instead.' % (like_key, like['name']))
    if not owner:                                      # no STATUS_PING_USER_ID: DM the server owner
        owner = str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
    target = find(chans, key)
    name = target['name'] if target else channel_name(like, key, env.get('EMOJI', '⭐'))
    print('Plan:')
    print('  channel: %s' % ('#%s already exists, reused' % target['name'] if target else
                             'create #%s next to #%s (same category and permissions)' % (name, like['name'])))
    print('  webhook: add one (or reuse the existing one)')
    print('  DM the link to the owner to save as %s' % secret if owner else '  owner unknown: no DM')
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    if not owner:
        print('\nCould not find who to DM (set the STATUS_PING_USER_ID variable). Nothing was changed.')
        return 1
    if not target:
        target = api('POST', '/guilds/%s/channels' % gid, {
            'name': name, 'type': 0, 'parent_id': like.get('parent_id'),
            'permission_overwrites': like.get('permission_overwrites') or [],
            'topic': env.get('TOPIC') or like.get('topic') or 'Private practice test: paper trades only, nothing here is a pick.'})
        if like.get('position') is not None:
            try:
                api('PATCH', '/guilds/%s/channels' % gid, [{'id': target['id'], 'position': like['position'] + 1}])
            except RuntimeError:
                pass   # order is cosmetic
        print('Created #%s.' % target['name'])
    hooks = [h for h in api('GET', '/channels/%s/webhooks' % target['id']) if h.get('token')]
    hook = hooks[0] if hooks else api('POST', '/channels/%s/webhooks' % target['id'], {'name': WEBHOOK_NAME})
    print('Webhook %s.' % ('reused' if hooks else 'created'))
    url = 'https://discord.com/api/webhooks/%s/%s' % (hook['id'], hook['token'])
    dm = api('POST', '/users/@me/channels', {'recipient_id': owner})
    api('POST', '/channels/%s/messages' % dm['id'], {'content': dm_text(target['name'], url, secret, env.get('REPO') or 'Kalshi-Formula-6'),
                                                    'allowed_mentions': {'parse': []}})
    print('Sent the owner a DM with the link (not shown here). Turn Administrator off for the bot again.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Run again to finish (it reuses what was already made).' % e)
        sys.exit(1)
