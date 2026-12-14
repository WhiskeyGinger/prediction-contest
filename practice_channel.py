"""🧪 Make a private Kalshi practice-test channel and its webhook (Practice channel workflow, run by hand).

mode=plan (default): show what would be done, change nothing.
mode=apply: 1) create the channel (e.g. ⭐-favorite-orders) right under an existing practice channel (LIKE, default
            resting-orders), copying its category and permissions, so it is private in exactly the same way,
            2) add a webhook to it (or reuse the one already there),
            3) save the webhook link straight into the repo's GitHub secrets (SECRET in REPO) when a token with
               "Secrets: Read and write" is set (SECRETS_TOKEN, else STARTER_TOKEN), and DM the owner that it's done;
               without such a token it DMs the link for the owner to save by hand (the old way).
The link is never printed in the log. Hands-off setup (2026-12-06): the bot keeps Manage Channels + Manage Webhooks and
can View the private practice category, so no Administrator toggling is needed. Safe to rerun: an existing channel or
webhook is reused, and saving the secret again just overwrites it with the same link.
"""
import base64
import json
import os
import sys
import urllib.error
import urllib.request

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


GH = 'https://api.github.com'
GH_OWNER = 'WhiskeyGinger'


def gh(token, method, path, body=None, opener=urllib.request.urlopen):
    req = urllib.request.Request(GH + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'User-Agent': 'OddsAndEnds-practice-channel', 'Content-Type': 'application/json'})
    with opener(req, timeout=30) as r:
        raw = r.read()
        return json.loads(raw) if raw else {}


def seal(public_key_b64, value):
    """GitHub secrets must be encrypted with the repo's public key (libsodium sealed box)."""
    from nacl import encoding, public
    box = public.SealedBox(public.PublicKey(public_key_b64.encode(), encoding.Base64Encoder()))
    return base64.b64encode(box.encrypt(value.encode())).decode()


def save_secret(token, repo, name, value, call=gh, encrypt=seal):
    """Store `value` as the Actions secret `name` in WhiskeyGinger/<repo>. Returns None on success, else a short reason."""
    try:
        key = call(token, 'GET', '/repos/%s/%s/actions/secrets/public-key' % (GH_OWNER, repo))
        call(token, 'PUT', '/repos/%s/%s/actions/secrets/%s' % (GH_OWNER, repo, name),
             {'encrypted_value': encrypt(key['key'], value), 'key_id': key['key_id']})
        return None
    except urllib.error.HTTPError as e:
        return 'GitHub %s (the token needs "Secrets: Read and write" on %s)' % (e.code, repo)
    except ImportError:
        return 'PyNaCl is not installed'
    except Exception as e:
        return type(e).__name__


def link_text(name, url):
    """secret = dm: just DM the link (for something outside GitHub, like an iPhone Shortcut)."""
    return ('🔗 **Webhook for #%s**: paste this into whatever should post there (e.g. your iPhone Shortcut\'s '
            '"Get contents of" URL):\n\n%s\n\n_Anyone with this link can post in the channel, so don\'t share it._'
            % (name, url))


def saved_text(name, secret, repo):
    return ('🧪 **#%s is ready** and its webhook is saved as `%s` in **%s**. Nothing for you to do: it starts posting '
            'on the next scan.' % (name, secret, repo))


def main(env=os.environ, api=None, save=save_secret):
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
        print('Can\'t find #%s to copy. Text channels the bot sees (%d): %s. Nothing was changed.\n'
              'If it is private, give the bot\'s role "View Channel" on its category (one time), or turn on Administrator for a minute.'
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
    gh_token = env.get('SECRETS_TOKEN') or env.get('STARTER_TOKEN') or ''
    repo = env.get('REPO') or 'Kalshi-Formula-6'
    dm_only = secret.lower() == 'dm'
    if dm_only: print('  secret: none (secret = dm), the link is DMed to the owner')
    else: print('  secret: save the link as %s in %s%s' % (secret, repo, '' if gh_token else ' (no GitHub token: DM it instead)'))
    print('  DM the owner when done' if owner else '  owner unknown: no DM')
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
    why = 'dm only' if dm_only else save(gh_token, repo, secret, url) if gh_token else 'no GitHub token'
    if why is None: print('Saved the webhook as GitHub secret %s in %s.' % (secret, repo))
    elif not dm_only: print('Could not save the secret automatically (%s); DMing the link instead.' % why)
    dm = api('POST', '/users/@me/channels', {'recipient_id': owner})
    text = (link_text(target['name'], url) if dm_only else
            saved_text(target['name'], secret, repo) if why is None else dm_text(target['name'], url, secret, repo))
    api('POST', '/channels/%s/messages' % dm['id'], {'content': text, 'allowed_mentions': {'parse': []}})
    print('Sent the owner a DM (%s).' % ('done, nothing to save' if why is None else 'with the link to save; not shown here'))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except RuntimeError as e:
        print('Stopped: %s. Run again to finish (it reuses what was already made).' % e)
        sys.exit(1)
