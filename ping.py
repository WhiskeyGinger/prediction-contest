"""🔔 Owner pings for private channels: every NEW message the bot posts in the given channels @mentions the owner, so
the owner can set the server to "Only @mentions" and still hear from #whisk3y and #my-assistant. Edits never ping
(Discord doesn't notify on edits), and nobody else is ever pinged by this. Variable OWNER_PINGS=off turns it off."""
import os
import re

MSG = re.compile(r'^/channels/(\d+)/messages/?$')


def add_ping(body, owner):
    """Body with '<@owner>' at the start of the text (once) and only the owner allowed to be pinged."""
    body = dict(body or {})
    tag = '<@%s>' % owner
    text = body.get('content') or ''
    if tag not in text:
        body['content'] = (tag + ' ' + text).rstrip()[:2000]
    am = dict(body.get('allowed_mentions') or {})
    parse = [p for p in am.get('parse') or [] if p != 'users']
    users = list(am.get('users') or [])
    if owner not in users and 'users' not in (am.get('parse') or []):
        users.append(owner)
    am['parse'] = parse
    if users:
        am['users'] = users
    body['allowed_mentions'] = am
    return body


class Pinging:
    """Wraps a Discord api callable (api(method, path, body)); other attributes pass straight through."""

    def __init__(self, api, channel_ids, owner):
        self._api, self._ids, self._owner = api, {str(i) for i in channel_ids if i}, str(owner or '')

    def _hit(self, method, path):
        m = MSG.match((path or '').split('?')[0])
        return method == 'POST' and m and m.group(1) in self._ids

    def __call__(self, method, path, body=None, *a, **k):
        if self._owner and self._hit(method, path) and isinstance(body, dict):
            body = add_ping(body, self._owner)
        return self._api(method, path, body, *a, **k)

    def upload(self, path, body, *a, **k):
        if self._owner and self._hit('POST', path) and isinstance(body, dict):
            body = add_ping(body, self._owner)
        return self._api.upload(path, body, *a, **k)

    def __getattr__(self, name):
        return getattr(self._api, name)


def wrap(api, channel_ids, owner, env=None):
    env = os.environ if env is None else env
    if not owner or (env.get('OWNER_PINGS') or '').strip().lower() == 'off':
        return api
    return Pinging(api, channel_ids, owner)
