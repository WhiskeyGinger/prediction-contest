"""🏆 Performance Center posts (WHISK3Y Blueprint item 074): a 📅 daily recap in #daily-recap every evening and a 📊 weekly
performance board in #weekly-performance every Sunday, from data the scanners already publish:
  * Kalshi paper ledger (paper_trades.json, Kalshi-Formula-6 research-data branch, via STARTER_TOKEN)
  * 🎓 Graduates posted to members (meme-radar radar-data ledger.csv)
  * 💼 insider buys and 🏛️ Congress trades (track.json on each repo's data branch)
Run by record.yml (hourly). MODE=auto posts the daily recap once after 9 PM Central and the weekly board once on Sundays
after 8 PM Central (a post with the same title already in the channel = skip, so it never posts twice). MODE=preview
prints both posts and sends nothing; MODE=daily / MODE=weekly posts now. Paper money only; no Odds API credits.
"""
import datetime as dt
import json
import os
import re
from zoneinfo import ZoneInfo

import record as R
from dashboard import track_block
from health import norm_channel

CT = ZoneInfo('America/Chicago')
GOLD, GREEN = 0xE0962B, 0x57F287
DAILY_HOUR, WEEKLY_HOUR = 21, 20
FOOT = 'Paper money ($10 per pick, simulated) · research, not financial or betting advice'


def local_day(iso):
    try:
        return dt.datetime.fromisoformat((iso or '').replace('Z', '+00:00')).astimezone(CT).date()
    except ValueError:
        return None


def usd(x):
    return ('+$%.2f' % x) if x >= 0 else ('−$%.2f' % -x)


def record_line(rows):
    s = R.stats(rows)
    if not s['settled']:
        return None
    return '%d–%d (%.0f%% won) · %s' % (s['wins'], s['losses'], 100 * s['win_rate'], usd(s['pnl']))


def dollars(detail):
    """'$288K' / '$3.2M' / '$15,001 - $50,000' -> a number for ranking (the low end of a range)."""
    m = re.search(r'\$([\d,.]+)\s*([KMB]?)', detail or '')
    if not m:
        return 0.0
    v = float(m.group(1).replace(',', '') or 0)
    return v * {'K': 1e3, 'M': 1e6, 'B': 1e9}.get(m.group(2), 1)


def closed_on(rows, days):
    return [r for r in rows if r['result'] in ('won', 'lost') and local_day(r['closed']) in days]


def daily(kalshi, meme, insider, congress, day):
    k_done = closed_on(kalshi, {day})
    k_new = [r for r in kalshi if local_day(r['at']) == day]
    k = record_line(k_done) or 'No picks settled today.'
    k += '\n%d new pick%s today.' % (len(k_new), '' if len(k_new) == 1 else 's') if k_new else '\nNew picks are paused while better formulas are tested.'
    g_done = closed_on(meme, {day})
    g = record_line(g_done) or 'No graduate trades finished today.'
    if g_done:
        best = max(g_done, key=lambda r: r['pnl'])
        if best['pnl'] > 0:
            g += '\nBest: %s %s on $10' % (best['what'], usd(best['pnl']))
    ins = [a for a in (insider or {}).get('alerts') or [] if a.get('posted') == day.isoformat()]
    con = [a for a in (congress or {}).get('alerts') or [] if a.get('posted') == day.isoformat()]
    m = '%d insider buy%s · %d Congress trade%s posted.' % (len(ins), '' if len(ins) == 1 else 's', len(con), '' if len(con) == 1 else 's')
    if ins:
        top = max(ins, key=lambda a: dollars(a.get('detail')))
        m += '\nBiggest: **%s** %s (%s)' % (top.get('ticker') or '?', top.get('detail') or '', (top.get('who') or '')[:60])
    return {'title': '📅 Daily recap · %s' % day.strftime('%a %b %-d'), 'color': GOLD,
            'description': 'How every scanner did today, in one place.',
            'fields': [{'name': '📈 Kalshi picks', 'value': k[:1024], 'inline': False},
                       {'name': '🎓 Meme coin graduates', 'value': g[:1024], 'inline': False},
                       {'name': '💼 Smart money', 'value': m[:1024], 'inline': False}],
            'footer': {'text': FOOT}}


def weekly(kalshi, meme, insider, congress, sunday):
    week = {sunday - dt.timedelta(days=i) for i in range(7)}
    start = min(week)

    def block(rows):
        wk = record_line(closed_on(rows, week)) or 'Nothing finished this week.'
        allt = record_line(rows) or 'No finished trades yet.'
        return '**This week:** %s\n**All time:** %s' % (wk, allt)
    live_k, cur_m, _ = R.split(kalshi, meme)
    return {'title': '📊 Weekly performance · %s–%s' % (start.strftime('%b %-d'), sunday.strftime('%b %-d')), 'color': GREEN,
            'description': 'Each feature\'s paper record: what actually makes money and what doesn\'t. Every win and loss counts.',
            'fields': [{'name': '📈 Kalshi spreads & totals', 'value': block(live_k)[:1024], 'inline': False},
                       {'name': '🎓 Meme coin graduates', 'value': block(cur_m)[:1024], 'inline': False},
                       {'name': '💼 Insider buys', 'value': track_block(insider, 'insider buys')[:1024], 'inline': False},
                       {'name': '🏛️ Congress trades', 'value': track_block(congress, 'Congress trades')[:1024], 'inline': False}],
            'footer': {'text': FOOT + ' · stock alerts are compared with the S&P 500'}}


def due(now):
    """Which posts are due at `now` in auto mode: 'daily' after 9 PM Central, 'weekly' on Sundays after 8 PM Central."""
    t = now.astimezone(CT)
    out = []
    if t.hour >= DAILY_HOUR:
        out.append('daily')
    if t.weekday() == 6 and t.hour >= WEEKLY_HOUR:
        out.append('weekly')
    return out


def channel(chans, name):
    hits = [c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == name]
    return hits[0] if len(hits) == 1 else None


def already(api, ch, title):
    msgs = api('GET', '/channels/%s/messages?limit=20' % ch['id']) or []
    return any(e.get('title') == title for m in msgs for e in m.get('embeds') or [])


def run(api, gid, data, now, mode='auto', show=print):
    kalshi, meme, insider, congress = data
    day = now.astimezone(CT).date()
    posts = {'daily': ('daily-recap', daily(kalshi, meme, insider, congress, day))}
    if mode in ('weekly', 'preview') or day.weekday() == 6:
        sunday = day - dt.timedelta(days=(day.weekday() + 1) % 7)
        posts['weekly'] = ('weekly-performance', weekly(kalshi, meme, insider, congress, sunday))
    want = {'auto': due(now), 'daily': ['daily'], 'weekly': ['weekly'], 'preview': []}.get(mode, [])
    if mode == 'preview':
        for k, (_, e) in posts.items():
            show('PREVIEW %s %s' % (k, json.dumps(e, ensure_ascii=False)))
        return 0
    chans = api('GET', '/guilds/%s/channels' % gid) or []
    for k in want:
        name, emb = posts[k]
        ch = channel(chans, name)
        if not ch:
            show('performance: #%s not found (or two of them), %s skipped' % (name, k)); continue
        if already(api, ch, emb['title']):
            show('performance: %s already posted' % k); continue
        api('POST', '/channels/%s/messages' % ch['id'], {'embeds': [emb], 'allowed_mentions': {'parse': []}})
        show('performance: %s posted in #%s' % (k, name))
    return 0


def load(env):
    tok = env.get('STARTER_TOKEN', '')
    kalshi = R.kalshi_rows(json.loads(R.gh_raw(tok, 'Kalshi-Formula-6', 'paper_trades.json', 'research-data')))
    meme = R.meme_rows(R.get(R.MEME_LEDGER))

    def track(repo):
        try:
            return json.loads(R.gh_raw(tok, repo, 'track.json', 'data'))
        except Exception:
            return None
    return kalshi, meme, track('insider-buys'), track('congress-trades')


def main(env=os.environ):
    from layout import Discord
    mode = (env.get('PERF_MODE') or 'auto').strip().lower()
    now = dt.datetime.now(dt.timezone.utc)
    if mode == 'auto' and not due(now):
        print('performance: nothing due at %s Central' % now.astimezone(CT).strftime('%a %H:%M'))
        return 0
    try:
        data = load(env)
    except Exception as e:
        print('performance: data unavailable (%s), nothing posted' % str(e)[:120])
        return 0
    api = Discord(env['DISCORD_BOT_TOKEN'])
    guilds = api('GET', '/users/@me/guilds') or []
    gid = next((g['id'] for g in guilds if channel(api('GET', '/guilds/%s/channels' % g['id']) or [], 'daily-recap')),
               guilds[0]['id'] if guilds else None)
    return run(api, gid, data, now, mode)


if __name__ == '__main__':
    raise SystemExit(main())
