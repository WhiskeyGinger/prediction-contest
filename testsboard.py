"""🧪 All tests board: every test, Kalshi and meme coins, with its record and win %, in one pinned message in the private
🧪┃strategy-testing-lab channel. Rebuilt hourly by record.yml and edited in place (Odds & Ends bot).

Sources (read-only): Kalshi-Formula-6 research-data paper_summary.json + shadow_summary.json (STARTER_TOKEN);
meme-radar radar-data summary.json (posted signals, practice tests, strategy lab, filters, smart money, bot dry run),
mitch-data / cult-data / breakout-data / chartfilter-data / bonddip-data summary.json and replay-data replay.json (public).
"""
import json
import urllib.error
import urllib.request

from health import norm_channel

OWNER = 'WhiskeyGinger'
RAW = 'https://raw.githubusercontent.com/%s/meme-radar/%s/%s'
MARK = 'All tests board'
CHANNEL = 'strategy-testing-lab'
KIND = {'lines': 'Spreads & totals', 'game': 'Game winners', 'pregame': 'Pre-game', 'weather': 'Weather'}
LIVE_KINDS = {'lines'}
TEST_NAMES = {'maker-test': '🪤 Resting orders', 'whale-test': '🐋 Whale follow', 'sharp-test': '🧠 Sharp bettors',
              'smartbar-test': '🎯 Smart bar', 'favorite-test': '⭐ Favorite orders', 'steam-test': '⚡ Line-move (steam)',
              'v2-test': '🌡️ Weather v2 test', 'v3-test': '🌡️ Weather v3 test'}


def money(x):
    return '—' if x is None else ('+$%.2f' % x if x >= 0 else '−$%.2f' % -x)


def line(name, wins, losses, pnl=None, avg=None, extra='', status='🟢'):
    """'🟢 Name · 12–9 · 57% won · +$14.20 · avg +3.1%/trade'."""
    n = (wins or 0) + (losses or 0)
    if not n:
        return '%s %s · no finished trades yet%s' % (status, name, (' · ' + extra) if extra else '')
    parts = ['%s **%s** · %d–%d · **%d%% won**' % (status, name, wins, losses, round(100 * wins / n))]
    if pnl is not None:
        parts.append(money(pnl))
    if avg is not None:
        parts.append('avg %+.1f%%/trade' % (100 * avg))
    if extra:
        parts.append(extra)
    return ' · '.join(parts)


def kalshi_lines(paper, shadow):
    live, retired = [], []
    for kind, d in (paper.get('by_kind') or {}).items():
        for ver, r in (d.get('by_formula') or {}).items():
            l = line('%s %s' % (KIND.get(kind, kind), ver), r.get('won'), r.get('lost'), r.get('pnl'), r.get('roi'),
                     ('%d open' % r['open']) if r.get('open') else '', '🟢' if kind in LIVE_KINDS else '⚪')
            (live if kind in LIVE_KINDS else retired).append(l)
    tests = []
    for tid, t in (shadow.get('tests') or {}).items():
        r, c = t.get('record') or {}, t.get('closing_price') or {}
        extra = 'closing price %+.1f¢' % (100 * c['avg']) if c.get('avg') is not None else ''
        l = line(TEST_NAMES.get(tid, tid), r.get('won'), r.get('lost'), r.get('pnl'), r.get('roi'), extra,
                 '⚪' if t.get('retired') else '🧪')
        (retired if t.get('retired') else tests).append(l)
    return live, tests, retired


def board(b, name, status='🟢', extra=''):
    b = b or {}
    return line(name, b.get('wins'), b.get('losses') if b.get('losses') is not None else (b.get('closed') or 0) - (b.get('wins') or 0),
                b.get('pnl'), b.get('avg_return'), extra or (('%d open' % b['open']) if b.get('open') else ''), status)


def lab_lines(rep, label):
    out = []
    for sid, v in sorted(((rep or {}).get('strategies') or {}).items(), key=lambda kv: -(kv[1].get('all', {}).get('pnl') or -1e9)):
        a = v.get('all') or {}
        n = a.get('finished') or 0
        wins = round((a.get('win_rate') or 0) * n)
        out.append(line(v.get('name', sid), wins, n - wins, a.get('pnl') if n else None, a.get('avg_return') if n else None,
                        ('%d rugs' % a['rugs']) if a.get('rugs') else '', '🧪'))
    return out


def finished(d, name, status='🧪'):
    """A {finished, wins, pnl, avg_return, open} record (Bonded Dip's results)."""
    d = d or {}
    n, w = d.get('finished') or 0, d.get('wins') or 0
    return line(name, w, n - w, d.get('pnl') if n else None, d.get('avg_return') if n else None,
                ('%d open' % d['open']) if d.get('open') else '', status)


def other_lines(s, others):
    """Meme tests with their own workflow and data branch (added Dec 8-23), plus the copy-bot dry run."""
    others = others or {}
    out = []
    bo = others.get('breakout') or {}
    if bo:
        b = bo.get('scoreboard') or {}
        out.append(board(b, '📈 Volume Breakout', '🧪', ('%d left out (bad price)' % b['bad_prices']) if b.get('bad_prices') else ''))
    cf = others.get('chartfilter') or {}
    if cf:
        out.append(board(cf.get('scoreboard'), '📊 Chart Filter', '🧪'))
    bd = (others.get('bonddip') or {}).get('results') or {}
    if bd:
        out.append(finished(bd.get('golden_zone'), '🪙 Bonded Dip (golden zone)'))
        out.append(finished(bd.get('fixed_rules'), '🪙 Bonded Dip, same coins on +50%/−30%/30 min'))
    cb = s.get('copy_bot') or {}
    if cb.get('finished'):
        out.append(line('🪞 Copy bot (dry run)', cb.get('wins'), cb['finished'] - (cb.get('wins') or 0), cb.get('pnl'),
                        cb.get('avg_return'), ('%d open' % cb['open']) if cb.get('open') else '', '🧪'))
    return out


def meme_lines(s, mitch, cult, others=None):
    posted = [board(s.get('graduate_scoreboard'), '🎓 Graduates (posted to members)', '🟢'),
              board(s.get('scoreboard'), '🐸 Radar (your private alerts)', '🟢')]
    practice = [board(s.get('graduate_practice_v2_scoreboard'), '🎓 Overnight graduates (same rules, not posted)', '🧪'),
                board(s.get('practice_v2_scoreboard'), '🐸 Radar near misses', '🧪'),
                board(s.get('creator_practice_scoreboard'), '🏅 Proven creators', '🧪'),
                board((mitch or {}).get('scoreboard'), "🔭 Mitch's" + (' (retired %s)' % (mitch or {})['retired'] if (mitch or {}).get('retired') else ''),
                      '⚪' if (mitch or {}).get('retired') else '🧪'),
                board((cult or {}).get('scoreboard'), '🗿 Cult coins', '🧪')] + other_lines(s, others)
    bot = s.get('bot_dry_run') or {}
    if bot.get('finished'):
        practice.append(line('🤖 Buying bot (dry run)', bot.get('wins'), bot['finished'] - (bot.get('wins') or 0), bot.get('bot_pnl'),
                             bot.get('avg_bot_return'), 'costs %.1f%%/round trip' % (100 * (bot.get('avg_roundtrip_cost') or 0)), '🧪'))
    signals = []
    ss = s.get('smart_signal') or {}
    w, wo = ss.get('with_smart') or {}, ss.get('without') or {}
    for label, d in (('🧠 Smart money holds it', w), ('🧠 No smart money', wo)):
        n = d.get('trades') or 0
        tp = d.get('take_profits') or 0
        signals.append(line(label, tp, n - tp, None, d.get('avg_return'), 'win = hit take profit', '🧪') if n else '🧪 %s · no finished trades yet' % label)
    for fid, f in ((s.get('graduate_filters') or {}).get('filters') or {}).items():
        b = f.get('blocked') or 0
        signals.append('🧪 **Filter: %s** · would block %d · %d rugs, %d winners among them%s' % (
            f.get('text', fid)[:60], b, f.get('rugs_blocked') or 0, f.get('winners_blocked') or 0,
            (' · blocked avg %+.0f%% vs kept %+.0f%%' % (100 * f['avg_return_blocked'], 100 * f['avg_return_kept']))
            if f.get('avg_return_blocked') is not None and f.get('avg_return_kept') is not None else ''))
    return posted, practice, signals


def embeds(kalshi, meme, lab_live, lab_replay, updated):
    live, tests, retired = kalshi
    posted, practice, signals = meme

    def field(name, rows):
        text, out = '', []
        for r in rows or ['—']:
            if len(text) + len(r) + 1 > 1000:
                out.append({'name': name if not out else name + ' (cont.)', 'value': text.strip(), 'inline': False}); text = ''
            text += r + '\n'
        out.append({'name': name if not out else name + ' (cont.)', 'value': text.strip() or '—', 'inline': False})
        return out
    e1 = {'title': '🧪 All tests · Kalshi', 'color': 0x3BA55C,
          'description': '🟢 live · 🧪 silent test · ⚪ retired. Win % = settled picks won. Paper money, $10 per pick.',
          'fields': field('📈 Live picks', live) + field('🧪 Practice tests', tests) + field('⚪ Retired', retired)}
    e2 = {'title': '🧪 All tests · Meme coins', 'color': 0xF2C230,
          'fields': field('🐸 Posted signals', posted) + field('🧪 Practice tests', practice) + field('🕵️ Signals and filters', signals)}
    e3 = {'title': '🧪 Strategy lab · same coins, different buy/sell rules', 'color': 0x9B59B6,
          'fields': field('Live (coins since Dec 7)', lab_live or ['🧪 No finished lab trades yet']) +
                    field('Replay (past coins)', lab_replay or ['🧪 Replay hasn\'t finished yet']),
          'footer': {'text': '%s · updates every hour · silent tests, not advice' % MARK}, 'timestamp': updated}
    return [e1, e2, e3]


def gather(get_raw, kalshi_json):
    def pub(branch, path):
        try:
            return json.loads(get_raw(RAW % (OWNER, branch, path)))
        except (urllib.error.URLError, ValueError, OSError):
            return {}
    s = pub('radar-data', 'summary.json')
    paper, shadow = kalshi_json('paper_summary.json'), kalshi_json('shadow_summary.json')
    others = {k: pub(k + '-data', 'summary.json') for k in ('breakout', 'chartfilter', 'bonddip')}
    return (kalshi_lines(paper, shadow), meme_lines(s, pub('mitch-data', 'summary.json'), pub('cult-data', 'summary.json'), others),
            lab_lines(s.get('strategy_lab'), 'live'), lab_lines(pub('replay-data', 'replay.json'), 'replay'))


def post(api, embs):
    """Edit the pinned board in 🧪┃strategy-testing-lab, or post and pin it the first time."""
    gid = api('GET', '/users/@me/guilds')[0]['id']
    ch = next((c for c in api('GET', '/guilds/%s/channels' % gid) if c.get('type') == 0 and norm_channel(c['name']) == CHANNEL), None)
    if not ch:
        return 'no #%s channel' % CHANNEL
    body = {'embeds': embs, 'allowed_mentions': {'parse': []}}
    for m in api('GET', '/channels/%s/pins' % ch['id']) or []:
        if any(MARK in ((e.get('footer') or {}).get('text') or '') for e in m.get('embeds') or []):
            api('PATCH', '/channels/%s/messages/%s' % (ch['id'], m['id']), body)
            return 'edited'
    m = api('POST', '/channels/%s/messages' % ch['id'], body)
    try:
        api('PUT', '/channels/%s/pins/%s' % (ch['id'], m['id']))
    except RuntimeError:
        pass
    return 'posted and pinned'
