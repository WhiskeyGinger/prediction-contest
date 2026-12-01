"""📊 Odds & Ends live dashboard: one public channel of boards that keep themselves up to date.

Runs right after the hourly health check (health.yml). Posts through the bot (DISCORD_BOT_TOKEN, already set) into the
channel whose name contains "dashboard", and edits the same messages every hour, so the channel always shows:
  1. 🩺 status: all scanners running, or how many are catching up (public wording, no internals);
  2. 📈 Kalshi picks: the CURRENT formula's paper record (old formulas stay in #track-record history);
  3. 🐋 whale buys: the biggest $5K+ Kalshi buys in the last few hours;
  4. 💼 smart money: insider-buy and Congress-trade track records (1 week / 30 / 90 days vs the S&P 500).
Public data only: practice tests and Meme radar stay in their private channels. Read-only everywhere else.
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
HEALTH_STATE = Path('.state/health.json')
GOLD = 0xF2C230
USERNAME_NOTE = 'Paper-tracked · Not a guarantee · Updates every hour'
CURRENT = {'game': 'v2', 'pregame': 'v2'}      # Kalshi formulas live on Discord now (weather picks are paused)
CURRENT_SINCE = 'Nov 28'
WHALE_MIN = 5000
HORIZONS = (('7', '1 week'), ('30', '30 days'), ('90', '90 days'))
OWNER = health.OWNER


def pct(x):
    return '%s%.1f%%' % ('+' if x >= 0 else '−', abs(x) * 100)


def status_embed(hstate, now):
    bad = hstate.get('bad') or {}
    checked = hstate.get('checked_at')
    scanners = [c for c in health.CHECKS if c[0] in bad]
    if not checked:
        line = '⚪ Status coming up after the next check.'
    elif not bad:
        line = '🟢 **All systems running.** Every scanner checked in on time.'
    elif scanners:
        line = '🟡 **%d of %d scanners catching up.** Alerts may be a little late; it fixes itself automatically.' % (
            len(scanners), len(health.CHECKS))
    else:
        line = '🟢 **All scanners running.**'
    when = stamp(checked).astimezone(health.CENTRAL).strftime('%-I:%M %p') if checked else '—'
    return {'title': '📊 Odds & Ends · Live dashboard', 'color': GOLD,
            'description': '%s\n\nEverything on this page updates itself every hour. Last update: **%s Central**.' % (line, when),
            'footer': {'text': USERNAME_NOTE}}


def kalshi_embed(paper, picks_channel):
    lines = []
    if paper is None:
        lines.append('Results are loading.')
    else:
        tot = {'trades': 0, 'won': 0, 'lost': 0, 'pnl': 0.0, 'spent': 0.0, 'open': 0}
        clv = []
        for kind, ver in CURRENT.items():
            k = (paper.get('by_kind') or {}).get(kind) or {}
            r = (k.get('by_formula') or {}).get(ver) or {}
            for f in tot:
                tot[f] += r.get(f) or 0
            c = (k.get('closing_price_by_formula') or {}).get(ver) or {}
            if c.get('n'):
                clv.append((c['n'], c['avg']))
        if not tot['trades']:
            lines.append('No picks yet on the current formula (live since %s). It only posts when Kalshi is clearly '
                         'out of line with the sharpest sportsbook, so quiet days are normal.' % CURRENT_SINCE)
        else:
            settled = tot['won'] + tot['lost']
            roi = tot['pnl'] / tot['spent'] if tot['spent'] else 0
            lines.append('**Record:** %d–%d%s' % (tot['won'], tot['lost'], ' · %d open' % tot['open'] if tot['open'] else ''))
            lines.append('**Paper P&L:** %s (%s) on $10 per pick' % (money(tot['pnl']), pct(roi)))
            if clv:
                n = sum(a for a, _ in clv); avg = sum(a * b for a, b in clv) / n
                lines.append('**Closing price:** %+.1f¢ per pick on average (%d checked). Positive means we bought '
                             'before the price moved our way.' % (100 * avg, n))
            if settled < 30:
                lines.append('_Small sample: judge it after 30+ settled picks._')
    if picks_channel:
        lines.append('Every pick: <#%s>' % picks_channel)
    return {'title': '📈 Kalshi picks · current formula (since %s)' % CURRENT_SINCE, 'color': GOLD,
            'description': '\n'.join(lines)[:4000]}


def whale_embed(report, now, whale_channel):
    rows = []
    if report:
        ws = sorted((w for w in report.get('whales') or [] if (w.get('dollars') or 0) >= WHALE_MIN),
                    key=lambda w: -w['dollars'])
        for w in ws[:5]:
            when = ago((now - stamp(w['at'])).total_seconds() / 3600)
            rows.append('**$%s** on **%s** at %d¢ · %s · %s' % (_k(w['dollars']), w.get('team') or w.get('title', '?'),
                                                               round(100 * (w.get('price') or 0)), w.get('matchup', ''), when))
    desc = '\n'.join(rows) if rows else 'No $%s+ buys on game markets in the last few hours.' % _k(WHALE_MIN)
    if whale_channel:
        desc += '\n\nLive feed: <#%s>' % whale_channel
    return {'title': '🐋 Biggest Kalshi buys right now', 'color': GOLD, 'description': desc[:4000]}


def _k(x):
    return '%.1fK' % (x / 1000) if x < 1e6 else '%.2fM' % (x / 1e6)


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
    target = next((cid for name, cid in chans.items() if 'dashboard' in name), None)
    if not target:
        print('No channel with "dashboard" in its name (the layout tool creates 📊┃dashboard). Nothing posted.')
        return 0
    try:
        hstate = json.loads(Path(health_path).read_text())
    except (OSError, ValueError):
        hstate = {}
    paper = gh_json(http, 'Kalshi-Formula-6', 'paper_summary.json', 'research-data')
    whales = gh_json(http, 'Kalshi-Formula-6', 'reports/whales-report.json', 'research-data')
    insider = gh_json(http, 'insider-buys', 'track.json', 'data')
    congress = gh_json(http, 'congress-trades', 'track.json', 'data')
    boards = [
        ('status', status_embed(hstate, now)),
        ('kalshi', kalshi_embed(paper, chans.get('kalshi-picks'))),
        ('whales', whale_embed(whales, now, chans.get('whale-buys'))),
        ('money', money_embed(insider, congress, chans.get('insider-buys'), chans.get('congress-trades'))),
    ]
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    if state.get('channel') != target:
        state = {'channel': target, 'ids': {}}
    ids = state.setdefault('ids', {})
    # Post in order the first time; any board whose message is gone forces a clean repost of all, keeping the order.
    missing = [k for k, _ in boards if k not in ids]
    if not missing:
        for key, emb in boards:
            s, _ = bot('PATCH', '/channels/%s/messages/%s' % (target, ids[key]), {'embeds': [emb]})
            if s not in (200, 204):
                missing.append(key)
    if missing:
        for key in list(ids):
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
