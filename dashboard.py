"""📊 Odds & Ends live dashboard: one public channel of boards that keep themselves up to date.

Runs right after the hourly health check (health.yml). Posts through the bot (DISCORD_BOT_TOKEN, already set) into the
channel called exactly "live-boards", and edits the same messages every hour, so the channel always shows:
  1. 🩺 status: all scanners running, or how many are catching up, plus 🟢/🟡 per public scanner (no internals);
  2. 💼 smart money: insider-buy and Congress-trade track records (1 week / 30 / 90 days vs the S&P 500);
  3. 🐸 Meme radar: paper results of the current version (alerts and graduates); the alerts stay in its private channel.
The two Kalshi boards were removed on 2026-12-23 (the owner removed Kalshi from the server on Dec 20).
Practice tests stay in their private channels. Read-only everywhere else.
Message ids live in .state/dashboard.json (Actions cache, shared with the health check).
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import health
from health import Http, stamp, ago, money, norm_channel

STATE = Path('.state/dashboard.json')
BOARDS_CHANNEL = 'live-boards'   # 2026-12-22: #dashboard now holds the web dashboard link (owner's onboarding spec)
HEALTH_STATE = Path('.state/health.json')
GOLD = 0xF2C230
USERNAME_NOTE = 'Paper-tracked · Not a guarantee · Updates every hour'
HORIZONS = (('7', '1 week'), ('30', '30 days'), ('90', '90 days'))
OWNER = health.OWNER
RETIRED = ('kalshi', 'whales')                       # boards that no longer exist; their old message gets this note, once
RETIRED_NOTE = {'title': 'Board retired', 'color': GOLD,
                'description': 'This board is no longer updated. The other boards in this channel still update every hour.'}


def pct(x):
    return '%s%.1f%%' % ('+' if x >= 0 else '−', abs(x) * 100)


def status_embed(hstate, now):
    bad = hstate.get('bad') or {}
    checked = hstate.get('checked_at')
    public = [c for c in health.CHECKS if c[0] not in health.PRIVATE_CHECKS and c[1] not in health.PAUSED]   # private and paused scanners stay off this page
    scanners = [c for c in public if c[0] in bad]
    if not checked:
        line = '⚪ Status coming up after the next check.'
    elif not bad:
        line = '🟢 **All systems running.** Every scanner checked in on time.'
    elif scanners:
        line = '🟡 **%d of %d scanners catching up.** Alerts may be a little late; it fixes itself automatically.' % (
            len(scanners), len(public))
    else:
        line = '🟢 **All scanners running.**'
    when = stamp(checked).astimezone(health.CENTRAL).strftime('%-I:%M %p') if checked else '—'
    # One line per public scanner (added 2026-12-17). The starter is plumbing, not a scanner members know.
    each = '' if not checked else '\n\n' + '\n'.join(
        '%s %s' % ('🟡' if c[0] in bad else '🟢', c[0].split(' ', 1)[-1]) for c in public if not c[0].startswith('⏱️'))
    return {'title': '📊 Odds & Ends · Live dashboard', 'color': GOLD,
            'description': '%s%s\n\nEverything on this page updates itself every hour. Last update: **%s Central**.' % (line, each, when),
            'footer': {'text': USERNAME_NOTE}}


def record(r):
    """'3–1 · 75% wins · 2 open' (win % only once something has settled)."""
    won, lost, open_ = r.get('won') or 0, r.get('lost') or 0, r.get('open') or 0
    text = '%d–%d' % (won, lost)
    if won + lost:
        text += ' · %d%% wins' % round(100 * won / (won + lost))
    if open_:
        text += ' · %d open' % open_
    return text


MEME_ROWS = (('scoreboard', '🟢 Alerts'), ('graduate_scoreboard', '🎓 Graduates'))
MEME_OLD = (('v1_scoreboard', 'alerts'), ('v1_graduate_scoreboard', 'graduates'))


def meme_embed(summary):
    """🐸 Meme radar's paper record for the current version (alerts and graduates), older versions as one note."""
    if summary is None:
        return {'title': '🐸 Meme radar · paper results', 'color': GOLD, 'description': 'Results are loading.'}
    ver = summary.get('version') or ''
    fields = []
    for key, name in MEME_ROWS:
        b = summary.get(key) or {}
        if not b.get('trades'):
            continue
        val = record({'won': b.get('wins'), 'lost': b.get('losses'), 'open': b.get('open')})
        if b.get('closed'):
            val += '\nAvg %s per trade · %s' % (pct(b.get('avg_return') or 0), money(b.get('pnl') or 0))
        fields.append({'name': name, 'value': val[:1024], 'inline': True})
    lines = []
    if not fields:
        lines.append('No trades yet on the current rules. The radar is in strict safety mode, so few alerts is normal.')
    old = ['%s %d–%d (%s)' % (n, b.get('wins', 0), b.get('losses', 0), money(b.get('pnl') or 0))
           for k, n in MEME_OLD for b in [summary.get(k) or {}] if b.get('closed')]
    if old:
        lines.append('_Earlier version (v1): %s._' % ', '.join(old))
    lines.append('$10 paper trades %s. Meme coins are very risky; this is a test, not advice.' %
                 (summary.get('version_text') or 'on each alert'))
    emb = {'title': '🐸 Meme radar · paper results%s' % (' (%s)' % ver if ver else ''), 'color': GOLD,
           'description': '\n'.join(lines)[:4000]}
    if fields:
        emb['fields'] = fields
    return emb


def meme_json(http):
    status, body, _ = http('https://raw.githubusercontent.com/%s/meme-radar/radar-data/summary.json' % OWNER, timeout=15)
    if status != 200:
        return None
    try:
        return json.loads(body.decode())
    except ValueError:
        return None


def track_block(ledger, noun):
    if ledger is None:
        return 'Loading.'
    alerts = ledger.get('alerts') or []
    parts = []
    for days, label in HORIZONS:
        rs = [a['results'][days] for a in alerts if days in (a.get('results') or {})]
        if rs:
            n = len(rs); avg = sum(r['ret'] for r in rs) / n; mkt = sum(r['spy'] for r in rs) / n
            beat = sum(r['ret'] > r['spy'] for r in rs)
            parts.append('**%s:** %s avg vs S&P %s · beat it %d of %d' % (label, pct(avg), pct(mkt), beat, n))
    head = '%d %s tracked' % (len(alerts), noun)
    if not parts:
        return head + '. First 1-week results show up 7 days after the first alert.'
    return head + '\n' + '\n'.join(parts)


def money_embed(insider, congress, ch_insider, ch_congress):
    ins = track_block(insider, 'insider buys')
    con = track_block(congress, 'Congress trades')
    return {'title': '💼 Smart money track record', 'color': GOLD, 'fields': [
        {'name': '💼 Insider buys', 'value': (ins + ('\nAlerts: <#%s>' % ch_insider if ch_insider else ''))[:1024]},
        {'name': '🏛️ Congress trades', 'value': (con + ('\nAlerts: <#%s>' % ch_congress if ch_congress else ''))[:1024]}],
        'footer': {'text': 'Each alert is priced at the next close after it was posted, then checked against the S&P 500.'}}


# --- I/O ---------------------------------------------------------------------------------------------------------------
def gh_json(http, repo, path, ref):
    status, body = http.gh('/repos/%s/%s/contents/%s?ref=%s' % (OWNER, repo, path, ref), raw=True)
    if status != 200:
        return None
    try:
        return json.loads(body.decode())
    except ValueError:
        return None


class Bot:
    def __init__(self, http, token):
        self.http, self.token = http, token

    def __call__(self, method, path, body=None, sleep=None):
        import time
        for _ in range(4):
            status, data, _ = self.http(health.DISCORD_API + path, method, body, auth='Bot ' + self.token)
            try:
                parsed = json.loads(data.decode()) if data else {}
            except ValueError:
                parsed = {}
            if status != 429:
                return status, parsed
            wait = parsed.get('retry_after', 2) if isinstance(parsed, dict) else 2
            (sleep or time.sleep)(min(float(wait), 30) + 0.5)   # the health check just used the same bot: wait our turn
        return status, parsed


def channels(bot):
    s, guilds = bot('GET', '/users/@me/guilds')
    if s != 200 or not guilds:
        print('Discord said %s when listing servers' % s)
        return {}
    s, chans = bot('GET', '/guilds/%s/channels' % guilds[0]['id'])
    return {norm_channel(c['name']): c['id'] for c in chans if c.get('type', 0) == 0} if s == 200 else {}


def main(now=None, env=os.environ, http=None, state_path=STATE, health_path=HEALTH_STATE):
    now = now or dt.datetime.now(dt.timezone.utc)
    http = http or Http(env.get('STARTER_TOKEN', ''))
    token = env.get('DISCORD_BOT_TOKEN', '')
    if not token:
        print('DISCORD_BOT_TOKEN missing: no dashboard.')
        return 0
    bot = Bot(http, token)
    chans = channels(bot)
    target = next((cid for name, cid in chans.items() if re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') == BOARDS_CHANNEL), None)   # never #dashboard (the web dashboard's link, 2026-12-22)
    if not target:
        print('No channel called "%s". Nothing posted.' % BOARDS_CHANNEL)
        return 0
    try:
        hstate = json.loads(Path(health_path).read_text())
    except (OSError, ValueError):
        hstate = {}
    insider = gh_json(http, 'insider-buys', 'track.json', 'data')
    congress = gh_json(http, 'congress-trades', 'track.json', 'data')
    meme = meme_json(http)
    boards = [
        ('status', status_embed(hstate, now)),
        ('money', money_embed(insider, congress, chans.get('insider-buys'), chans.get('congress-trades'))),
        ('meme', meme_embed(meme)),
    ]
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    if state.get('channel') != target:
        state = {'channel': target, 'ids': {}}
    ids = state.setdefault('ids', {})
    for key in [k for k in RETIRED if k in ids]:         # nothing is deleted; a failed edit is tried again next hour
        s, _ = bot('PATCH', '/channels/%s/messages/%s' % (target, ids[key]), {'embeds': [RETIRED_NOTE]})
        if s in (200, 204, 404):
            ids.pop(key)
    # Post in order the first time; any board whose message is gone forces a clean repost of all, keeping the order.
    missing = [k for k, _ in boards if k not in ids]
    if not missing:
        for key, emb in boards:
            s, _ = bot('PATCH', '/channels/%s/messages/%s' % (target, ids[key]), {'embeds': [emb]})
            if s not in (200, 204):
                missing.append(key)
    if missing:
        for key in [k for k, _ in boards if k in ids]:
            bot('DELETE', '/channels/%s/messages/%s' % (target, ids.pop(key)))
        for key, emb in boards:
            s, msg = bot('POST', '/channels/%s/messages' % target, {'embeds': [emb], 'allowed_mentions': {'parse': []}})
            if s in (200, 201) and msg.get('id'):
                ids[key] = msg['id']
            else:
                print('dashboard post failed: %s %s' % (key, s))
    print('dashboard:', {k: ('ok' if k in ids else 'failed') for k, _ in boards}, 'reposted' if missing else 'edited')
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state))
    return 0


if __name__ == '__main__':
    sys.exit(main())
