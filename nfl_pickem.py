"""🏈 Weekly NFL pick'em sheet for the owner's personal channel (moved here from Kalshi-Formula-6 on 2026-12-20, when
Kalshi went on hold; that repo is private and can't run without paid GitHub minutes).

Free data only: ESPN's public scoreboard (no key, no Odds API credits). For every game of the current NFL week:
  * the pick = the betting favorite: no-vig chance from ESPN's moneyline (closing line, else opening), else from the
    point spread (normal model, 13.45-point spread), so the pick is the team most likely to win straight up;
  * the tiebreaker = the week's last game's over/under (usually Monday night), rounded to a whole number.

One sheet per week, posted from Tuesday 10 AM Central (picks are needed by Wednesday), then edited in place when a line
moves. Picks freeze at kickoff and get ✅/❌ from final scores. If a pick flips before kickoff, a short 🔄 message
posts. When a new week starts, "🏁 Week N results" posts last week's score and the season record.

Posts as the bot in NFL_PICKEM_CHANNEL (default #my-teams in 🏠 PERSONAL); never in any other channel.
MODE: run (default) · preview (prints the sheet, posts and saves nothing) · now (post the sheet even before Tuesday).
"""
import datetime as dt
import json
import math
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo('America/Chicago')
API = 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard'
DISCORD = 'https://discord.com/api/v10'
STATE = Path('.state/nfl_pickem.json')
COLOR = 0x8BFF2E
TOSSUP = 0.55
SPREAD_SD = 13.45
POST_FROM = (1, 10)      # Tuesday 10 AM Central (weekday, hour)
UA = 'OddsAndEnds-pickem'


def get_json(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with opener(req, timeout=20) as r:
        return json.loads(r.read().decode())


# --- odds -------------------------------------------------------------------------------------------------------------
def american(x):
    """'-176' / '+148' / 'EVEN' -> implied probability (with the book's margin), or None."""
    if x is None:
        return None
    s = str(x).strip().upper()
    if s in ('EVEN', 'EV', 'PK'):
        return 0.5
    try:
        v = float(s.replace('+', ''))
    except ValueError:
        return None
    if v == 0 or -100 < v < 100:
        return None
    return 100 / (v + 100) if v > 0 else -v / (-v + 100)


def norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def home_chance(odds):
    """(chance the home team wins, how it was priced) from an ESPN odds block, or (None, None)."""
    if not odds:
        return None, None
    ml = odds.get('moneyline') or {}
    for when in ('close', 'open'):
        h = american(((ml.get('home') or {}).get(when) or {}).get('odds'))
        a = american(((ml.get('away') or {}).get(when) or {}).get('odds'))
        if h and a:
            return h / (h + a), 'moneyline'
    h, a = american((odds.get('homeTeamOdds') or {}).get('moneyLine')), american((odds.get('awayTeamOdds') or {}).get('moneyLine'))
    if h and a:
        return h / (h + a), 'moneyline'
    spread = odds.get('spread')
    try:
        spread = float(spread)
    except (TypeError, ValueError):
        spread = None
    if spread is not None:                     # ESPN's spread is the home team's line: -3 = home favored by 3
        return norm_cdf(-spread / SPREAD_SD), 'spread'
    return None, None


def total(odds):
    try:
        return float((odds or {}).get('overUnder'))
    except (TypeError, ValueError):
        return None


# --- games ------------------------------------------------------------------------------------------------------------
def city(name):
    """'Kansas City Chiefs' -> 'Kansas City', 'New York Jets' -> 'NY Jets' (how pick sheets name teams)."""
    head, _, nick = (name or '').rpartition(' ')
    if head in ('New York', 'Los Angeles'):
        return ('NY ' if head == 'New York' else 'LA ') + nick
    return head or name


def stamp(s):
    s = s.replace('Z', '+00:00')
    if len(s) == 22 and s[16] == '+':            # '2026-12-20T01:20+00:00' (ESPN omits seconds)
        s = s[:16] + ':00' + s[16:]
    return dt.datetime.fromisoformat(s)


def games(board):
    """Every game on the scoreboard, kickoff order."""
    out = []
    for e in board.get('events') or []:
        try:
            c = e['competitions'][0]
            teams = {t['homeAway']: t for t in c['competitors']}
            home, away = teams['home'], teams['away']
            start = stamp(e['date'])
        except (KeyError, IndexError, TypeError, ValueError):
            continue
        odds = (c.get('odds') or [None])[0]
        p, how = home_chance(odds)
        done = bool(((c.get('status') or e.get('status') or {}).get('type') or {}).get('completed'))
        try:
            hs, as_ = float(home.get('score')), float(away.get('score'))
        except (TypeError, ValueError):
            hs = as_ = None
        out.append({'id': str(e.get('id')), 'start': start, 'home': home['team']['displayName'], 'away': away['team']['displayName'],
                    'p_home': p, 'how': how, 'total': total(odds), 'done': done,
                    'winner': None if not done or hs is None else 'TIE' if hs == as_ else home['team']['displayName'] if hs > as_ else away['team']['displayName'],
                    'points': None if not done or hs is None else int(hs + as_)})
    return sorted(out, key=lambda g: (g['start'], g['away']))


def week_key(board):
    s, w = board.get('season') or {}, board.get('week') or {}
    if not s.get('year') or not w.get('number'):
        return None
    return '%s-%s-%s' % (s['year'], s.get('type', 2), w['number'])


def week_label(key):
    y, t, n = key.split('-')
    return {'3': 'Playoffs round %s' % n}.get(t, 'Week %s' % n)


def pick_of(g):
    if g['p_home'] is None:
        return None, None
    return (g['home'], g['p_home']) if g['p_home'] >= 0.5 else (g['away'], 1 - g['p_home'])


# --- messages ---------------------------------------------------------------------------------------------------------
def clock(t):
    return t.astimezone(CENTRAL).strftime('%I:%M %p').lstrip('0')


def game_line(g, rec, now):
    team, p = (rec or {}).get('pick'), (rec or {}).get('p')
    away, home = city(g['away']), city(g['home'])
    if team == g['away']:
        away = '**%s**' % away
    elif team == g['home']:
        home = '**%s**' % home
    if not team:
        tail = ' — no line yet'
    else:
        tail = ' — %.0f%%' % (p * 100) + (' ⚠️ toss-up' if p < TOSSUP else '') + (' 📏' if rec.get('how') == 'spread' else '')
        if g['winner']:
            tail += ' ✅' if g['winner'] == team else ' ➖ tie' if g['winner'] == 'TIE' else ' ❌'
        elif now >= g['start']:
            tail += ' 🔒'
    return '`%8s` %s at %s%s' % (clock(g['start']), away, home, tail)


def fields_for(rows, name):
    out, cur = [], ''
    for r in rows:
        if len(cur) + len(r) + 1 > 1000:
            out.append({'name': name if not out else name + ' (cont.)', 'value': cur, 'inline': False}); cur = ''
        cur += ('\n' if cur else '') + r
    if cur:
        out.append({'name': name if not out else name + ' (cont.)', 'value': cur, 'inline': False})
    return out


def sheet(key, gs, picks, now, season):
    days, fields = {}, []
    for g in gs:
        lt = g['start'].astimezone(CENTRAL)
        days.setdefault(lt.strftime('%A, %b ') + str(lt.day), []).append(game_line(g, picks.get(g['id']), now))
    for d, rows in days.items():
        fields += fields_for(rows, d)
    tb = picks.get('_tiebreaker')
    if tb and gs:
        last = gs[-1]
        line = '**%d points** — %s at %s (over/under %g)' % (tb['points'], city(last['away']), city(last['home']), tb['line'])
        if last['points'] is not None:
            line += '\nFinal: **%d** (off by %d)' % (last['points'], abs(last['points'] - tb['points']))
        fields.append({'name': '🎯 Tiebreaker (total points, last game)', 'value': line, 'inline': False})
    chosen = [picks[g['id']]['pick'] for g in gs if (picks.get(g['id']) or {}).get('pick')]
    if chosen:
        fields.append({'name': '📋 Quick copy (sheet order)', 'value': ', '.join(city(t) for t in chosen)[:1024], 'inline': False})
    graded = [g for g in gs if (picks.get(g['id']) or {}).get('pick') and g['winner'] and g['winner'] != 'TIE']
    if graded:
        right = sum(g['winner'] == picks[g['id']]['pick'] for g in graded)
        tot_r, tot_g = season.get('right', 0) + right, season.get('games', 0) + len(graded)
        fields.append({'name': '🧾 This week', 'value': '**%d of %d** right so far · season **%d of %d** (%.0f%%)' % (
            right, len(graded), tot_r, tot_g, tot_r / tot_g * 100), 'inline': False})
    return {'title': '🏈 NFL %s pick sheet' % week_label(key), 'color': COLOR,
            'description': '**Bold** = the pick: the betting favorite to win straight up. The %% is its chance to win. '
                           '⚠️ = coin flip (under %.0f%%). 📏 = no moneyline yet, priced from the point spread. '
                           'Updates itself when lines move; a 🔄 alert posts if a pick flips before kickoff. '
                           'Picks lock 🔒 at kickoff, then show ✅/❌.' % (TOSSUP * 100),
            'fields': fields[:25], 'timestamp': now.isoformat(),
            'footer': {'text': 'Odds: ESPN (free) · Times Central · Not a guarantee'}}


def change_embed(changes, now):
    rows = ['🔄 %s at %s: now **%s** (%.0f%%), was %s' % (city(g['away']), city(g['home']), city(new['pick']), new['p'] * 100, city(old['pick']))
            for g, old, new in changes]
    return {'title': '🔄 Pick change%s' % ('' if len(changes) == 1 else 's'), 'color': 0xE67E22,
            'description': 'The betting line moved enough to flip %s (often injury or lineup news). Update your sheet if you already sent it.'
                           % ('this pick' if len(changes) == 1 else 'these picks'),
            'fields': fields_for(rows, 'Changed'), 'timestamp': now.isoformat()}


def results_embed(key, right, n, tb, actual, season, now):
    lines = ['**%d of %d** right (%.0f%%)' % (right, n, right / n * 100 if n else 0)]
    if tb is not None and actual is not None:
        lines.append('Tiebreaker: picked **%d**, actual **%d** (off by %d)' % (tb, actual, abs(actual - tb)))
    if season.get('games'):
        lines.append('Season: **%d of %d** (%.0f%%) over %d week%s' % (season['right'], season['games'], season['right'] / season['games'] * 100,
                                                                     season['weeks'], '' if season['weeks'] == 1 else 's'))
    return {'title': '🏁 %s results' % week_label(key), 'color': COLOR, 'description': '\n'.join(lines), 'timestamp': now.isoformat()}


# --- Discord (as the bot, one channel only) -----------------------------------------------------------------------------
class Bot:
    def __init__(self, token, opener=urllib.request.urlopen, sleep=None, tries=3):
        import time
        self.token, self.opener, self.sleep, self.tries = token, opener, sleep or time.sleep, tries

    def __call__(self, method, path, body=None):
        # Discord is busy at :37 (several bot workflows start together): retry a 429 / 5xx / network error a couple of
        # times instead of reading it as "no channel" and going red.
        for attempt in range(self.tries):
            st, data, wait = self._once(method, path, body)
            if not (st is None or st == 429 or st >= 500) or attempt == self.tries - 1:
                return st, data
            self.sleep(min(wait or 2.0 * (attempt + 1), 10))
        return st, data

    def _once(self, method, path, body=None):
        req = urllib.request.Request(DISCORD + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={'Authorization': 'Bot ' + self.token, 'User-Agent': 'DiscordBot (https://github.com/WhiskeyGinger, 1.0)',
                                              'Content-Type': 'application/json'})
        try:
            with self.opener(req, timeout=20) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if raw else {}), None
        except urllib.error.HTTPError as e:
            try:
                wait = float((e.headers or {}).get('Retry-After') or 0) or None
            except (TypeError, ValueError):
                wait = None
            return e.code, None, wait
        except (urllib.error.URLError, OSError):
            return None, None, None


def find_channel(api, name, log=None):
    st, guilds = api('GET', '/users/@me/guilds')
    if guilds is None and log:
        log('Discord did not list the servers (HTTP %s)' % st)
    for g in guilds or []:
        st, chans = api('GET', '/guilds/%s/channels' % g['id'])
        for c in chans or []:
            n = c.get('name', '').lower()
            if c.get('type') == 0 and (n == name or n.endswith('-' + name) or n.endswith('┃' + name)):
                return c['id']
    return None


def message(embed, ping=None):
    m = {'embeds': [embed], 'allowed_mentions': {'parse': []}}
    if ping:
        m['content'] = '<@%s>' % ping
        m['allowed_mentions'] = {'parse': [], 'users': [ping]}
    return m


# --- run --------------------------------------------------------------------------------------------------------------
def due(now, wk, mode):
    if wk.get('message_id') or mode == 'now':
        return True
    c = now.astimezone(CENTRAL)
    since_tue = ((c.weekday() - 1) % 7, c.hour)
    return since_tue >= (0, POST_FROM[1]) and since_tue < (5, 0)   # Tuesday 10 AM through Saturday (before any Sunday games)


def update_picks(wk, gs, now):
    """Refresh picks of games not started yet; returns [(game, old, new)] flips after the sheet was posted."""
    changes = []
    for g in gs:
        rec = wk['picks'].get(g['id'])
        if rec and now >= g['start']:
            continue                                   # frozen at kickoff
        team, p = pick_of(g)
        if not team:
            continue
        new = {'pick': team, 'p': round(p, 4), 'how': g['how']}
        if rec and rec.get('pick') and rec['pick'] != team and wk.get('message_id'):
            changes.append((g, rec, new))
        wk['picks'][g['id']] = new
    if gs and gs[-1]['total'] is not None and now < gs[-1]['start']:
        wk['picks']['_tiebreaker'] = {'points': int(gs[-1]['total'] + 0.5), 'line': gs[-1]['total']}
    return changes


def grade(wk, gs):
    graded = [g for g in gs if (wk['picks'].get(g['id']) or {}).get('pick') and g['winner'] and g['winner'] != 'TIE']
    right = sum(g['winner'] == wk['picks'][g['id']]['pick'] for g in graded)
    return right, len(graded)


def run(env=os.environ, now=None, fetch=get_json, api=None, state_path=STATE, log=print):
    now = now or dt.datetime.now(dt.timezone.utc)
    mode = (env.get('MODE') or 'run').lower()
    try:
        st = json.loads(Path(state_path).read_text())
    except (OSError, ValueError):
        st = {}
    st.setdefault('weeks', {}); st.setdefault('season', {})
    board = fetch(API)
    key = week_key(board)
    if not key:
        log('ESPN scoreboard has no week: nothing to do'); return 0
    gs = games(board)
    if not gs:
        log('No games this week'); return 0
    if mode != 'preview' and api is None:
        if not env.get('DISCORD_BOT_TOKEN'):
            log('DISCORD_BOT_TOKEN missing'); return 1
        api = Bot(env['DISCORD_BOT_TOKEN'])
    ping = (env.get('OWNER_ID') or '').strip() or None
    out = []                                          # (embed, ping?) to send, in order

    # Last week's results, once its games are final (fetched again by week number).
    for k, wk in sorted(st['weeks'].items()):
        if k == key or wk.get('graded') or not wk.get('message_id'):
            continue
        y, t, n = k.split('-')
        try:
            old = games(fetch('%s?seasontype=%s&week=%s&dates=%s' % (API, t, n, y)))
        except Exception:
            continue
        if not old or not all(g['done'] for g in old if g['id'] in wk['picks']):
            continue
        right, n_g = grade(wk, old)
        s = st['season']; s['right'] = s.get('right', 0) + right; s['games'] = s.get('games', 0) + n_g; s['weeks'] = s.get('weeks', 0) + 1
        tb = (wk['picks'].get('_tiebreaker') or {}).get('points')
        last = [g for g in old if g['id'] in wk['picks']]
        out.append(('send', results_embed(k, right, n_g, tb, last[-1]['points'] if last else None, s, now), ping))
        wk['graded'] = True

    wk = st['weeks'].setdefault(key, {'picks': {}})
    changes = update_picks(wk, gs, now)
    if due(now, wk, mode):
        if changes:
            out.append(('send', change_embed(changes, now), ping))
        out.append(('sheet', sheet(key, gs, wk['picks'], now, st['season']), ping))

    if mode == 'preview':
        for kind, e, _ in out:
            log(json.dumps(e, indent=1, default=str))
        if not out:
            log('Not due yet (posts from Tuesday 10 AM Central). Picks so far: %s' % {city(v['pick']): v['p'] for k2, v in wk['picks'].items() if k2 != '_tiebreaker'})
        return 0

    ch = None
    if out:
        # Remember the channel id: listing the servers is Discord's most rate-limited call, and at :37 it kept answering 429
        # even after retries (2026-12-22). A remembered id that Discord refuses is forgotten and looked up again next run.
        name = (env.get('NFL_PICKEM_CHANNEL') or 'my-teams').strip().lower()
        known = st.get('channel') or {}
        ch = known.get('id') if known.get('name') == name else None
        if not ch:
            ch = find_channel(api, name, log)
            if not ch:
                log('No #%s channel the bot can see: nothing posted' % name); return 1
            st['channel'] = {'name': name, 'id': ch}
    for kind, e, p in out:
        if kind == 'sheet':
            fp = json.dumps({'f': e['fields'], 'd': e['description']}, sort_keys=True)
            if wk.get('message_id') and wk.get('fp') == fp:
                log('Sheet unchanged'); continue
            if wk.get('message_id'):
                stc, _ = api('PATCH', '/channels/%s/messages/%s' % (ch, wk['message_id']), {'embeds': [e], 'allowed_mentions': {'parse': []}})
                if stc and stc < 300:
                    wk['fp'] = fp; log('Sheet edited'); continue
            stc, msg = api('POST', '/channels/%s/messages' % ch, message(e, p))
            if stc and stc < 300 and (msg or {}).get('id'):
                wk['message_id'], wk['fp'] = msg['id'], fp; log('Sheet posted')
            else:
                log('Discord %s posting the sheet' % stc)
        else:
            stc, _ = api('POST', '/channels/%s/messages' % ch, message(e, p))
            log('%s: Discord %s' % (e['title'], stc))
        if stc in (403, 404):
            st.pop('channel', None)                   # channel gone or bot shut out: find it again next run
    Path(state_path).parent.mkdir(parents=True, exist_ok=True)
    Path(state_path).write_text(json.dumps(st))
    return 0


if __name__ == '__main__':
    sys.exit(run())
