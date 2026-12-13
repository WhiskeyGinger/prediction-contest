"""📒 Public track record page: every Kalshi pick and every posted 🎓 meme-coin graduate signal, with its result.

Run hourly by the starter (record.yml). Reads the Kalshi paper ledger (paper_trades.json on Kalshi-Formula-6's
research-data branch, via STARTER_TOKEN) and meme-radar's public ledger.csv (radar-data branch), and writes one
self-contained page (site/index.html) that the workflow publishes to GitHub Pages:
https://whiskeyginger.github.io/prediction-contest/
Everything is paper-tracked ($10 per pick, simulated). Nothing is hidden: wins, losses and still-open picks, by version.
"""
import base64
import csv
import datetime as dt
import html
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

OWNER = 'WhiskeyGinger'
URL = 'https://whiskeyginger.github.io/prediction-contest/'
MEME_LEDGER = 'https://raw.githubusercontent.com/%s/meme-radar/radar-data/ledger.csv' % OWNER
KIND = {'lines': '🏈 Spreads & totals', 'game': '🏟️ Game winners', 'pregame': '⏰ Pre-game', 'weather': '🌡️ Weather'}


def gh_raw(token, repo, path, ref, opener=urllib.request.urlopen):
    req = urllib.request.Request('https://api.github.com/repos/%s/%s/contents/%s?ref=%s' % (OWNER, repo, path, ref),
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github.raw+json',
                                          'User-Agent': 'OddsAndEnds-record'})
    with opener(req, timeout=60) as r:
        return r.read().decode()


def get(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={'User-Agent': 'OddsAndEnds-record'})
    with opener(req, timeout=60) as r:
        return r.read().decode()


def kalshi_rows(trades):
    out = []
    for t in trades:
        status = t.get('status')
        if status not in ('won', 'lost', 'open', 'void', 'push'):
            continue
        out.append({'src': 'kalshi', 'at': t.get('opened_at', ''), 'closed': t.get('settled_at') or '',
                    'what': t.get('label') or t.get('ticker', ''), 'detail': '%s at %d¢' % (t.get('side', ''), round(100 * (t.get('price') or 0))),
                    'group': KIND.get(t.get('kind'), t.get('kind') or ''), 'version': t.get('formula') or '',
                    'result': status, 'pnl': t.get('pnl'), 'cost': t.get('cost') or 10, 'no': t.get('pick_no'), 'kind': t.get('kind')})
    return out


def meme_rows(text):
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if r.get('strategy') != 'graduate' or (r.get('practice') or '').lower() == 'true':
            continue                                         # only graduates that were actually posted to members
        pnl = float(r['pnl']) if r.get('pnl') not in (None, '') else None
        closed = r.get('status') == 'closed'
        out.append({'src': 'meme', 'at': r.get('posted_at') or r.get('opened') or '', 'closed': r.get('closed') or '',
                    'what': '$' + (r.get('symbol') or '?')[:20], 'detail': (r.get('reason') or '').replace('_', ' ') if closed else 'watching',
                    'group': '🎓 Graduates', 'version': r.get('version') or '',
                    'result': ('won' if (pnl or 0) > 0 else 'lost') if closed else 'open', 'pnl': pnl, 'cost': 10, 'mint': r.get('mint')})
    return out


LIVE_KINDS = {'lines'}          # Kalshi pick types posting to members now (game winners and weather are paused)


def latest(rows):
    vs = sorted({r['version'] for r in rows if r['version']}, key=lambda v: (len(v), v))
    return vs[-1] if vs else ''


def split(kalshi, meme):
    """(live Kalshi, current meme, retired/paused of both). Live = a pick type still posting, at its newest version."""
    lines = [r for r in kalshi if r.get('kind') in LIVE_KINDS]
    v = latest(lines)
    live_k = [r for r in lines if r['version'] == v]
    mv = latest(meme)
    cur_m = [r for r in meme if r['version'] == mv]
    retired = [r for r in kalshi if r not in live_k] + [r for r in meme if r not in cur_m]
    return live_k, cur_m, retired


def stats(rows):
    done = [r for r in rows if r['result'] in ('won', 'lost') and r['pnl'] is not None]
    pnl = sum(r['pnl'] for r in done)
    cost = sum(r['cost'] for r in done) or 1
    wins = sum(1 for r in done if r['result'] == 'won')
    return {'settled': len(done), 'wins': wins, 'losses': len(done) - wins, 'open': sum(1 for r in rows if r['result'] == 'open'),
            'win_rate': wins / len(done) if done else None, 'pnl': round(pnl, 2), 'roi': pnl / cost if done else None}


def curve(rows, w=560, h=120):
    """Inline SVG of cumulative P&L over settled picks, oldest first."""
    done = sorted([r for r in rows if r['result'] in ('won', 'lost') and r['pnl'] is not None], key=lambda r: r['closed'] or r['at'])
    if len(done) < 2:
        return ''
    pts, run = [0.0], 0.0
    for r in done:
        run += r['pnl']
        pts.append(run)
    lo, hi = min(pts + [0]), max(pts + [0])
    span = (hi - lo) or 1
    xy = ['%.1f,%.1f' % (i * w / (len(pts) - 1), h - (p - lo) / span * h) for i, p in enumerate(pts)]
    zero = h - (0 - lo) / span * h
    color = '#3BA55C' if pts[-1] >= 0 else '#E03C3C'
    return ('<svg viewBox="0 0 %d %d" preserveAspectRatio="none" class="curve" role="img" aria-label="Running profit">'
            '<line x1="0" y1="%.1f" x2="%d" y2="%.1f" class="zero"/><polyline points="%s" style="stroke:%s"/></svg>'
            % (w, h, zero, w, zero, ' '.join(xy), color))


def money(x):
    return '—' if x is None else ('+$%.2f' % x if x >= 0 else '−$%.2f' % -x)


def pct(x):
    return '—' if x is None else '%.0f%%' % (100 * x)


def when(iso):
    try:
        return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).astimezone(dt.timezone(dt.timedelta(hours=-6))).strftime('%b %d')
    except (ValueError, AttributeError):
        return ''


def section(title, blurb, rows):
    s = stats(rows)
    by_version = {}
    for r in rows:
        by_version.setdefault((r['group'], r['version']), []).append(r)
    vers = ''.join('<tr><td>%s</td><td>%s</td><td>%d–%d</td><td>%s</td><td class="%s">%s</td></tr>' % (
        html.escape(g), html.escape(v), st['wins'], st['losses'], pct(st['win_rate']), 'up' if st['pnl'] >= 0 else 'down', money(st['pnl']))
        for (g, v), rs in sorted(by_version.items()) for st in [stats(rs)] if st['settled'] or st['open'])
    def row(r):
        return '<tr class="%s"><td>%s</td><td>%s<div class="sub">%s · %s</div></td><td><span class="tag %s">%s</span></td><td class="%s">%s</td></tr>' % (
        r['result'], when(r['at']), html.escape(r['what']), html.escape(r['detail']), html.escape(r['group'] + ' ' + r['version']),
        r['result'], {'won': 'Won', 'lost': 'Lost', 'open': 'Open'}.get(r['result'], r['result'].title()),
        'up' if (r['pnl'] or 0) >= 0 else 'down', money(r['pnl']) if r['pnl'] is not None else '')
    ordered = [row(r) for r in sorted(rows, key=lambda r: r['at'], reverse=True)]
    head = '<tr><th>Date</th><th>Pick</th><th>Result</th><th>Profit</th></tr>'
    body = head + ''.join(ordered[:25])
    if len(ordered) > 25:
        body += '</table><details><summary>Show all %d picks</summary><table class="trades">%s%s</table></details><table class="trades">' % (
            len(ordered), head, ''.join(ordered[25:]))
    return '''<section>
<h2>%s</h2><p class="blurb">%s</p>
<div class="tiles"><div><b>%d–%d</b><span>won–lost</span></div><div><b>%s</b><span>win rate</span></div>
<div><b class="%s">%s</b><span>profit on $10 picks</span></div><div><b>%s</b><span>return per $ risked</span></div><div><b>%d</b><span>still open</span></div></div>
%s
<details><summary>By version</summary><table class="small"><tr><th>Type</th><th>Version</th><th>Record</th><th>Win %%</th><th>Profit</th></tr>%s</table></details>
<table class="trades">%s</table>
</section>''' % (title, blurb, s['wins'], s['losses'], pct(s['win_rate']), 'up' if s['pnl'] >= 0 else 'down', money(s['pnl']),
                  pct(s['roi']), s['open'], curve(rows), vers, body)


CSS = '''*{box-sizing:border-box}body{margin:0;background:#0d0f0c;color:#e8e6df;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
header{padding:28px 18px 10px;max-width:900px;margin:auto}h1{margin:0;font-size:26px;letter-spacing:.5px}h1 span{color:#d4a017}
.lead{color:#b9b6ab;margin:8px 0 0}.note{background:#1a1d17;border:1px solid #2c3127;border-radius:10px;padding:10px 12px;color:#b9b6ab;font-size:13px;margin-top:14px}
main{max-width:900px;margin:auto;padding:0 18px 40px}section{margin-top:28px}h2{margin:0 0 4px;font-size:20px}.blurb{margin:0 0 12px;color:#9d9a8f}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px}.tiles div{background:#161914;border:1px solid #262b22;border-radius:10px;padding:10px}
.tiles b{display:block;font-size:20px}.tiles span{color:#9d9a8f;font-size:12px}.up{color:#3BA55C}.down{color:#E03C3C}
.curve{width:100%;height:120px;margin:12px 0;background:#121510;border-radius:10px}.curve polyline{fill:none;stroke-width:2.2;vector-effect:non-scaling-stroke}
.curve .zero{stroke:#3a4034;stroke-dasharray:4 4;vector-effect:non-scaling-stroke}details{margin:8px 0}summary{cursor:pointer;color:#d4a017}
table{width:100%;border-collapse:collapse;margin-top:8px}th{text-align:left;color:#9d9a8f;font-weight:600;font-size:12px;padding:6px 4px;border-bottom:1px solid #262b22}
td{padding:7px 4px;border-bottom:1px solid #1d2119;vertical-align:top}.sub{color:#8a877d;font-size:12px}.small td,.small th{font-size:13px}
.tag{font-size:12px;padding:2px 8px;border-radius:20px;background:#262b22}.tag.won{background:#1f3a26;color:#6fd38c}.tag.lost{background:#3d1f1f;color:#f08a8a}.tag.open{background:#3a3318;color:#e6c55a}
footer{max-width:900px;margin:auto;padding:0 18px 30px;color:#7d7a70;font-size:12px}a{color:#d4a017}'''


def invite_link(token, opener=urllib.request.urlopen):
    """A permanent invite made by a person (not a bot), preferably in #welcome or #rules; '' if none."""
    if not token:
        return ''
    def call(path):
        req = urllib.request.Request('https://discord.com/api/v10' + path, headers={'Authorization': 'Bot ' + token, 'User-Agent': 'OddsAndEnds-record'})
        with opener(req, timeout=30) as r:
            return json.loads(r.read().decode())
    try:
        gid = call('/users/@me/guilds')[0]['id']
        invites = [i for i in call('/guilds/%s/invites' % gid) if not i.get('max_age') and not (i.get('inviter') or {}).get('bot')]
    except (urllib.error.URLError, ValueError, OSError, IndexError, KeyError):
        return ''
    invites.sort(key=lambda i: (0 if any(w in (i.get('channel') or {}).get('name', '') for w in ('welcome', 'rules')) else 1, -(i.get('uses') or 0)))
    return 'https://discord.gg/%s' % invites[0]['code'] if invites else ''


def page(kalshi, meme, now, invite=''):
    live_k, cur_m, retired = split(kalshi, meme)
    k, m = stats(live_k), stats(cur_m)
    total = round((k['pnl'] or 0) + (m['pnl'] or 0), 2)
    return '''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Odds &amp; Ends · Track record</title><meta name="description" content="Every pick Odds &amp; Ends has posted, wins and losses, updated hourly.">
<style>%s</style></head><body>
<header><h1>ODDS <span>&amp;</span> ENDS · Track record</h1>
<p class="lead">Every pick our scanners have posted in Discord, with its result. Nothing deleted, nothing cherry-picked. Updated every hour.</p>
<div class="note">📒 <b>Paper-tracked:</b> each pick is "bought" with a simulated $10 at the price when it was posted, fees included. No real money. Research only, not financial advice. What's live now: <b class="%s">%s</b> on %d settled picks. Retired and paused formulas are further down, results included.</div></header>
<main>%s%s%s</main>
<footer>Last updated %s UTC%s</footer></body></html>''' % (
        CSS, 'up' if total >= 0 else 'down', money(total), k['settled'] + m['settled'],
        section('📈 Kalshi picks · live now', 'Prediction-market picks where Kalshi\'s price looks off compared with sharp sportsbooks. $10 per pick.', live_k),
        section('🎓 Meme coin graduates · current version', 'Solana meme coins that just left Pump.fun and passed our safety checks. Still in testing 🧪: high risk, $10 per signal.', cur_m),
        section('🗄️ Retired and paused formulas', 'Earlier versions we stopped posting because they didn\'t work. Kept here so the record is complete.', retired) if retired else '',
        now.strftime('%b %d, %Y %H:%M'), (' · <a href="%s">Join Odds &amp; Ends on Discord</a>' % invite) if invite else '')


def main(env=os.environ, out=Path('site')):
    token = (env.get('STARTER_TOKEN') or '').strip()
    kalshi, meme = [], []
    try:
        kalshi = kalshi_rows(json.loads(gh_raw(token, 'Kalshi-Formula-6', 'paper_trades.json', 'research-data')))
    except (urllib.error.URLError, ValueError, OSError) as e:
        print('Kalshi ledger unreadable (%s)' % type(e).__name__)
    try:
        meme = meme_rows(get(MEME_LEDGER))
    except (urllib.error.URLError, OSError) as e:
        print('meme ledger unreadable (%s)' % type(e).__name__)
    if not kalshi and not meme:
        print('Nothing to publish.')
        return 1
    out.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    (out / 'index.html').write_text(page(kalshi, meme, now, invite_link((env.get('DISCORD_BOT_TOKEN') or '').strip())))
    live_k, cur_m, retired = split(kalshi, meme)
    summary = {'updated': now.isoformat(), 'kalshi_live': stats(live_k), 'meme_current': stats(cur_m), 'retired': stats(retired)}
    (out / 'record.json').write_text(json.dumps(dict(summary, picks=kalshi + meme), default=str))
    print('RECORD_JSON ' + json.dumps(summary))
    bot = (env.get('DISCORD_BOT_TOKEN') or '').strip()
    if bot:                                            # 🧪 All tests board in the private 🧪┃strategy-testing-lab channel
        try:
            import testsboard as TB
            from contest import Discord
            kj = lambda name: json.loads(gh_raw(token, 'Kalshi-Formula-6', name, 'research-data'))
            def safe_kj(name):
                try:
                    return kj(name)
                except (urllib.error.URLError, ValueError, OSError):
                    return {}
            print('tests board:', TB.post(Discord(bot), TB.embeds(*TB.gather(get, safe_kj), now.isoformat())))
        except RuntimeError as e:
            print('tests board not updated: %s' % str(e)[:150])
    return 0


if __name__ == '__main__':
    sys.exit(main())
