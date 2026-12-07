"""🏈 Fantasy football board (workflow fantasy.yml, members' channel #🏈┃fantasy-football in 🏈 SPORTS).

Not tied to anyone's league: it pulls together what the experts and the crowd are saying, and checks it against how
players are actually being used. Three posts:

1. 🏈 Waiver board (Tuesday from 9 AM Central, once per NFL week): the best pickups for the coming week.
   - Experts: this week's waiver columns, found through news feeds (Bing News, Google News, and a few fantasy sites'
     own feeds). Each outlet that names a player counts once. Only names are counted; nothing is republished.
   - Crowd: Sleeper's most-added players (all Sleeper leagues) and ESPN's roster % and its change this week.
   - Usage (nflverse, free open NFL data): snap share, targets and carries over the last weeks, so each pick gets a
     plain reason. "🔍 Under the radar": usage jumping while few experts mention him yet.
2. 🗓️ Fantasy playoff schedules (with the waiver board, weeks before the fantasy final): which teams' players face the
   easiest defenses in the fantasy playoff weeks (FANTASY_PLAYOFF_WEEKS, default 15,16,17), from fantasy points (PPR)
   each defense has allowed to each position this season.
3. 🚨 Inactive alerts (every game day): from 2 hours before each kickoff, fantasy-relevant players newly ruled Out or
   Doubtful (Sleeper's injury status), with who to start instead; game-time decisions in the first post of a slot.

All free (no keys, no Odds API credits). Every source is optional: if one is down the board says what it used.
Posts through the channel's webhook: secret DISCORD_FANTASY_WEBHOOK, or (if that secret isn't set) the bot finds
#fantasy-football itself and uses that channel's own webhook. Never falls back to any other channel.
Picture cards (house style, cardkit.py) on the waiver board and inactive alerts when DISCORD_PICK_IMAGES is on;
both ping the 🔔 Fantasy Football role (made by the bot and given to the owner; FANTASY_ROLE_ID overrides).
MODE: run (default) · preview (prints everything, posts nothing, saves nothing) · now (posts both boards now).
"""
import csv
import datetime as dt
import html
import io
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo('America/Chicago')
EASTERN = ZoneInfo('America/New_York')            # nflverse kickoff times are Eastern
STATE = Path('.state/fantasy.json')
PLAYERS_CACHE = Path('.state/sleeper_players.json')
NFLVERSE = 'https://github.com/nflverse/nflverse-data/releases/download/'
SLEEPER = 'https://api.sleeper.app/v1/'
ESPN_PLAYERS = ('https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl/seasons/%d/segments/0/leaguedefaults/3'
                '?view=kona_player_info')
UA = {'User-Agent': 'Mozilla/5.0 (OddsAndEnds fantasy board; +https://github.com/WhiskeyGinger/prediction-contest)',
      'Accept': '*/*'}
WHO = {'username': 'Odds & Ends · Fantasy Football',
       'avatar_url': 'https://raw.githubusercontent.com/WhiskeyGinger/prediction-contest/main/brand/avatars/analyst.png'}
POSITIONS = ('QB', 'RB', 'WR', 'TE')
TEAM_FIX = {'LA': 'LAR', 'JAC': 'JAX', 'WSH': 'WAS', 'OAK': 'LV', 'SD': 'LAC', 'STL': 'LAR'}
BOARD_DAY, BOARD_HOUR = 1, 9                      # Tuesday 9 AM Central
BOARD_SIZE, RADAR_SIZE = 8, 4
OWNED_MAX = 60.0                                  # a "waiver" player: rostered in under 60% of ESPN leagues
MAX_ARTICLES = 24
ALERT_LEAD_MIN = 120                              # inactive alerts start 2 h before kickoff
SITE_FEEDS = ['https://www.thefantasyfootballers.com/feed/', 'https://football.razzball.com/feed/',
              'https://www.rotoballer.com/feed', 'https://www.profootballnetwork.com/feed/',
              'https://www.cbssports.com/rss/headlines/fantasy/football/', 'https://www.fantasypros.com/feed/']


def playoff_weeks(env=os.environ):
    return [int(w) for w in (env.get('FANTASY_PLAYOFF_WEEKS') or '15,16,17').split(',') if w.strip().isdigit()]


# --- small helpers ----------------------------------------------------------------------------------------------------
def norm(name):
    """'Amon-Ra St. Brown Jr.' -> 'amon ra st brown' (for matching names across sources and in article text)."""
    s = re.sub(r"[^a-z0-9 ]+", ' ', html.unescape(str(name or '')).lower().replace("'", '').replace('’', ''))
    words = [w for w in s.split() if w not in ('jr', 'sr', 'ii', 'iii', 'iv', 'v')]
    return ' '.join(words)


def team(t):
    t = (t or '').upper()
    return TEAM_FIX.get(t, t)


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def fetch(url, headers=None, timeout=30, limit=12_000_000):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def get_json(url, headers=None):
    return json.loads(fetch(url, headers, timeout=60, limit=80_000_000).decode('utf-8', 'replace'))   # Sleeper's player list is ~15 MB


def get_csv(url):
    return list(csv.DictReader(io.StringIO(fetch(url, limit=60_000_000).decode('utf-8', 'replace'))))


def load(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data))


# --- schedule ---------------------------------------------------------------------------------------------------------
def kickoff(g):
    try:
        d = dt.datetime.strptime('%s %s' % (g['gameday'], g.get('gametime') or '13:00'), '%Y-%m-%d %H:%M')
    except (KeyError, ValueError):
        return None
    return d.replace(tzinfo=EASTERN)


def season_games(games, now):
    """Regular-season and playoff games of the current NFL season (the latest season that has a game near `now`)."""
    seasons = sorted({int(g['season']) for g in games if g.get('season', '').isdigit()})
    for s in reversed(seasons):
        gs = [g for g in games if g.get('season') == str(s)]
        first = min((kickoff(g) for g in gs if kickoff(g)), default=None)
        if first and first - dt.timedelta(days=30) <= now:
            return s, gs
    return (seasons[-1] if seasons else now.year), []


def upcoming_week(gs, now):
    """The regular-season week whose games come next (Tuesday after week 13 -> 14). None after the regular season."""
    weeks = sorted({int(g['week']) for g in gs if g.get('game_type') == 'REG' and kickoff(g) and kickoff(g) > now})
    return weeks[0] if weeks else None


# --- usage (nflverse) -------------------------------------------------------------------------------------------------
def usage(stats, snaps, season):
    """{(norm name, team): {'pos', 'name', 'team', 'weeks': {week: {...}}}} for skill players this regular season."""
    out = {}
    for r in stats:
        if r.get('season') != str(season) or r.get('season_type') != 'REG' or r.get('position') not in POSITIONS:
            continue
        k = (norm(r.get('player_display_name') or r.get('player_name')), team(r.get('team')))
        p = out.setdefault(k, {'name': r.get('player_display_name') or r.get('player_name'), 'pos': r['position'],
                               'team': k[1], 'gsis': r.get('player_id'), 'weeks': {}})
        p['weeks'][int(r['week'])] = {'ppr': num(r.get('fantasy_points_ppr')), 'targets': num(r.get('targets')),
                                      'carries': num(r.get('carries')), 'tshare': num(r.get('target_share')),
                                      'opp': team(r.get('opponent_team')), 'snap': None}
    for r in snaps:
        if r.get('season') != str(season) or r.get('game_type') != 'REG':
            continue
        k = (norm(r.get('player')), team(r.get('team')))
        if k in out:
            w = out[k]['weeks'].setdefault(int(r['week']), {'ppr': 0.0, 'targets': 0.0, 'carries': 0.0, 'tshare': 0.0,
                                                            'opp': team(r.get('opponent')), 'snap': None})
            w['snap'] = round(num(r.get('offense_pct')) * (100 if num(r.get('offense_pct')) <= 1 else 1))
    return out


def trend(p, last_week):
    """Usage over the last 3 played weeks up to `last_week`: snaps now vs before, opportunities, points."""
    ws = [w for w in sorted(p['weeks']) if w <= last_week][-3:]
    if not ws:
        return None
    cur, prev = p['weeks'][ws[-1]], [p['weeks'][w] for w in ws[:-1]]
    opp = lambda w: w['targets'] + w['carries']
    snap_prev = [w['snap'] for w in prev if w['snap'] is not None]
    return {'week': ws[-1], 'recent': ws[-1] == last_week, 'snap': cur['snap'],
            'snap_before': round(sum(snap_prev) / len(snap_prev)) if snap_prev else None,
            'opps': opp(cur), 'opps_before': round(sum(opp(w) for w in prev) / len(prev), 1) if prev else None,
            'targets': cur['targets'], 'carries': cur['carries'], 'ppr': cur['ppr'],
            'ppr_avg': round(sum(p['weeks'][w]['ppr'] for w in ws) / len(ws), 1),
            'targets_list': [int(p['weeks'][w]['targets']) for w in ws]}


def jumping(t):
    """Usage clearly up: snaps +15 points to 50%+, or 5+ more touches/targets than before (to 8+)."""
    if not t or not t['recent']:
        return False
    snap_up = t['snap'] is not None and t['snap_before'] is not None and t['snap'] >= 50 and t['snap'] - t['snap_before'] >= 15
    opp_up = t['opps_before'] is not None and t['opps'] >= 8 and t['opps'] - t['opps_before'] >= 5
    return snap_up or opp_up


# --- defenses & playoff schedules -------------------------------------------------------------------------------------
def allowed(stats, season):
    """{(defense, pos): PPR points allowed per game} and per-position ranks (1 = allows the most = easiest)."""
    games = {}
    for r in stats:
        if r.get('season') != str(season) or r.get('season_type') != 'REG' or r.get('position') not in POSITIONS:
            continue
        k = (team(r.get('opponent_team')), r['position'])
        games.setdefault(k, {}).setdefault(int(r['week']), 0.0)
        games[k][int(r['week'])] += num(r.get('fantasy_points_ppr'))
    per = {k: sum(v.values()) / len(v) for k, v in games.items() if v}
    ranks = {}
    for pos in POSITIONS:
        order = sorted((k for k in per if k[1] == pos), key=lambda k: -per[k])
        for i, k in enumerate(order, 1):
            ranks[k] = i
    return per, ranks


def playoff_schedules(gs, ranks, weeks):
    """{(team, pos): [(week, 'vs'/'@', opp, rank)], avg rank} for the fantasy playoff weeks."""
    out = {}
    teams = {team(g['home_team']) for g in gs} | {team(g['away_team']) for g in gs}
    for t in teams:
        for pos in POSITIONS:
            rows = []
            for w in weeks:
                g = next((g for g in gs if g.get('game_type') == 'REG' and int(g['week']) == w
                          and t in (team(g['home_team']), team(g['away_team']))), None)
                if not g:
                    rows.append((w, '', 'BYE', None))
                    continue
                home = team(g['home_team']) == t
                opp = team(g['away_team'] if home else g['home_team'])
                rows.append((w, 'vs' if home else '@', opp, ranks.get((opp, pos))))
            rs = [r[3] for r in rows if r[3]]
            out[(t, pos)] = {'games': rows, 'avg': sum(rs) / len(rs) if rs else None}
    return out


def ordinal(n):
    return '%d%s' % (n, 'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th'))


def schedule_board(sched, weeks, n=6):
    lines = ['Ranks = fantasy points each defense has allowed to that position this season (1st = allows the most).', '']
    for pos in POSITIONS:
        rows = sorted(((t, v) for (t, p), v in sched.items() if p == pos and v['avg']), key=lambda x: x[1]['avg'])
        if not rows:
            continue
        fmt = lambda v: ', '.join('BYE' if o == 'BYE' else '%s %s (%s)' % (h, o, ordinal(r) if r else '?') for _, h, o, r in v['games'])
        lines.append('**%s** — easiest: ' % pos + ' · '.join('**%s** %s' % (t, fmt(v)) for t, v in rows[:n]))
        lines.append('   toughest: ' + ', '.join(t for t, _ in rows[-3:]))
    return {'title': '🗓️ Fantasy playoff schedules · Weeks %s' % '–'.join(map(str, [weeks[0], weeks[-1]])),
            'description': '\n'.join(lines)[:4000], 'color': 0x3BA55D,
            'footer': {'text': 'Start players with easy matchups in your playoff weeks · free nflverse data · not advice'}}


# --- crowd: Sleeper & ESPN --------------------------------------------------------------------------------------------
def sleeper_players(now, get=get_json, cache=PLAYERS_CACHE, max_age=dt.timedelta(hours=20)):
    """Sleeper's full player list (~5 MB). Sleeper asks for this call sparingly, so it's cached: 20 hours for the
    waiver board; on game days 45 minutes, only inside the 2 hours before kickoffs (about 10-15 reads a week)."""
    c = load(cache, {})
    if c.get('at') and now - dt.datetime.fromisoformat(c['at']) < max_age and c.get('players'):
        return c['players']
    raw = get(SLEEPER + 'players/nfl')
    keep = ('full_name', 'first_name', 'last_name', 'position', 'team', 'injury_status', 'depth_chart_order',
            'depth_chart_position', 'search_rank', 'gsis_id', 'active')
    players = {pid: {k: p.get(k) for k in keep} for pid, p in raw.items()
               if isinstance(p, dict) and (p.get('position') in POSITIONS) and p.get('team')}
    save(cache, {'at': now.isoformat(), 'players': players})
    return players


def trending(get=get_json, hours=48, limit=60):
    return get(SLEEPER + 'players/nfl/trending/add?lookback_hours=%d&limit=%d' % (hours, limit))


def espn_owned(season, get=get_json):
    """{norm name: (percent owned, percent change this week)} across ESPN leagues."""
    f = {'players': {'limit': 1000, 'sortPercOwned': {'sortPriority': 1, 'sortAsc': False},
                     'filterSlotIds': {'value': [0, 2, 4, 6, 23]}}}
    data = get(ESPN_PLAYERS % season, {'X-Fantasy-Filter': json.dumps(f), 'Accept': 'application/json'})
    out = {}
    for row in data.get('players') or []:
        p = row.get('player') or {}
        o = p.get('ownership') or {}
        k = norm(p.get('fullName'))
        if k and (k not in out or num(o.get('percentOwned')) > out[k][0]):
            out[k] = (round(num(o.get('percentOwned')), 1), round(num(o.get('percentChange')), 1))
    return out


# --- experts: this week's waiver columns ------------------------------------------------------------------------------
def rss_items(xml_bytes):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    items = []
    for it in root.iter():
        if it.tag.split('}')[-1] not in ('item', 'entry'):
            continue
        def get(*names):                               # (an empty XML element is falsy, so no `or` chains here)
            return next((c for n in names for c in it if c.tag.split('}')[-1] == n), None)
        t, l, d = get('title'), get('link'), get('description', 'summary')
        p, s = get('pubDate', 'published', 'updated'), get('source')
        link = (l.text or l.get('href') or '').strip() if l is not None else ''
        items.append({'title': html.unescape((t.text or '') if t is not None else '').strip(), 'link': link,
                      'desc': (d.text or '') if d is not None else '', 'date': (p.text or '') if p is not None else '',
                      'source': ((s.text or '') if s is not None else '').strip()})
    return items


def item_date(s):
    from email.utils import parsedate_to_datetime
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        try:
            d = dt.datetime.fromisoformat(s.strip().replace('Z', '+00:00'))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def is_waiver_column(item, week, now):
    t = item['title'].lower()
    if 'waiver' not in t or any(x in t for x in ('dynasty', 'nba', 'mlb', 'nhl', 'basketball', 'baseball', 'hockey')):
        return False
    weeks = [int(w) for w in re.findall(r'week\s*(\d{1,2})', t)]
    if weeks and week not in weeks:
        return False
    d = item_date(item['date'])
    return d is None or now - d <= dt.timedelta(days=4 if weeks else 3)


def real_link(link):
    """Bing News wraps links (apiclick.aspx?...&url=...); unwrap them."""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    return q['url'][0] if 'apiclick' in link and q.get('url') else link


def outlet(item):
    """One key per outlet, whether we saw its domain (fantasypros.com) or its name in Google News (FantasyPros)."""
    host = urllib.parse.urlparse(item['link']).netloc.lower()
    if 'news.google.' in host or 'bing.com' in host:
        return re.sub(r'[^a-z0-9]', '', (item.get('source') or host).lower())
    parts = [x for x in host.split('.') if x not in ('www', 'm', 'amp', 'football', 'sports', 'com', 'net', 'org', 'co', 'uk')]
    return parts[-1] if parts else host


def merge_outlets(cols):
    """'yahoosports' and 'yahoo' are the same outlet: a key that starts with a shorter key becomes that key."""
    keys = sorted({c['outlet'] for c in cols}, key=len)
    for c in cols:
        c['outlet'] = next((k for k in keys if len(k) >= 3 and c['outlet'].startswith(k)), c['outlet'])
    return cols


def find_columns(week, now, get=fetch, log=print):
    """This week's waiver columns: [{'outlet', 'title', 'link', 'text'}] (text = title + feed summary until read)."""
    q = urllib.parse.quote('fantasy football waiver wire week %d' % week)
    feeds = ['https://www.bing.com/news/search?q=%s&format=rss' % q,
             'https://news.google.com/rss/search?q=%s+when:4d&hl=en-US&gl=US&ceid=US:en' % q] + SITE_FEEDS
    seen, cols, read = set(), [], 0
    for f in feeds:
        try:
            items = rss_items(get(f))
            read += 1
        except (urllib.error.URLError, OSError, ValueError) as e:
            log('feed unavailable: %s (%s)' % (urllib.parse.urlparse(f).netloc, type(e).__name__))
            continue
        for it in items:
            it['link'] = real_link(it['link'])
            if not is_waiver_column(it, week, now):
                continue
            o = outlet(it)
            if not o or (o, it['title'].lower()) in seen:
                continue
            seen.add((o, it['title'].lower()))
            cols.append({'outlet': o, 'title': it['title'], 'link': it['link'],
                         'text': it['title'] + ' ' + re.sub('<[^>]+>', ' ', html.unescape(it['desc']))})
    return cols, read, len(feeds)


def read_column(col, get=fetch):
    """Adds the article's text (Google News links are redirect pages, so those keep their headline + summary)."""
    if 'news.google.' in col['link']:
        return col
    try:
        page = get(col['link'], timeout=20, limit=3_000_000).decode('utf-8', 'replace')
    except (urllib.error.URLError, OSError, ValueError):
        return col
    page = re.sub(r'(?is)<(script|style|noscript|nav|footer|header|aside)[^>]*>.*?</\1>', ' ', page)
    col['text'] += ' ' + html.unescape(re.sub(r'<[^>]+>', ' ', page))
    col['read'] = True
    return col


def mentions(cols, names):
    """{norm name: set of outlets that name him} (each outlet counts once however many columns it wrote)."""
    texts = {}
    for c in cols:
        texts.setdefault(c['outlet'], []).append(' %s ' % norm(c['text']))
    out = {}
    for o, ts in texts.items():
        for n in names:
            if len(n.split()) >= 2 and any(' %s ' % n in t for t in ts):
                out.setdefault(n, set()).add(o)
    return out


# --- the waiver board -------------------------------------------------------------------------------------------------
def fill_in_for(p, players, rank):
    """A teammate at his position who is out and usually ranks ahead of him (the opportunity behind the pickup)."""
    best = None
    for q in players.values():
        if (team(q.get('team')) == p['team'] and q.get('position') == p['pos'] and q.get('injury_status') in ('Out', 'IR', 'Doubtful', 'PUP')
                and q.get('search_rank') and q['search_rank'] < min(rank or 9999, 250)):
            if best is None or q['search_rank'] < best['search_rank']:
                best = q
    return best


STARTER_RANKS = {'QB': 14, 'RB': 30, 'WR': 36, 'TE': 10}     # season points-per-game rank that's rostered nearly everywhere


def likely_rostered(use):
    """Keys of players whose season points per game make them every-league starters (used when ESPN's roster % is
    missing for a player, so stars never show up as "pickups")."""
    out = set()
    for pos, n in STARTER_RANKS.items():
        ppg = [(sum(w['ppr'] for w in p['weeks'].values()) / len(p['weeks']), k) for k, p in use.items()
               if p['pos'] == pos and len(p['weeks']) >= 3]
        out |= {k for _, k in sorted(ppg, reverse=True)[:n]}
    return out


def candidates(use, players, owned, trend_adds, cols_mentions, last_week, sched):
    stars = likely_rostered(use)
    by_name = {}
    for pid, q in players.items():
        by_name.setdefault((norm(q.get('full_name') or '%s %s' % (q.get('first_name'), q.get('last_name'))), team(q.get('team'))), (pid, q))
    adds = {a['player_id']: (i + 1, a.get('count', 0)) for i, a in enumerate(trend_adds or [])}
    rows = []
    keys = set(use) | {k for k in by_name if by_name[k][0] in adds}
    for k in keys:
        p = use.get(k)
        pid, q = by_name.get(k, (None, {}))
        if p is None:
            p = {'name': q.get('full_name') or k[0].title(), 'pos': q.get('position'), 'team': k[1], 'weeks': {}}
        if p['pos'] not in POSITIONS or q.get('injury_status') in ('Out', 'IR', 'PUP', 'Sus'):
            continue
        own = owned.get(k[0]) if owned else None
        if own and own[0] >= OWNED_MAX:
            continue
        if not own and (k in stars or (q.get('search_rank') and q['search_rank'] <= 60)):
            continue                                   # no ESPN roster %: skip obvious every-league starters
        t = trend(p, last_week)
        experts = cols_mentions.get(k[0], set())
        add = adds.get(pid)
        if not (experts or add or jumping(t)):
            continue
        score = 2.0 * len(experts)
        if add:
            score += max(0.0, 3.0 - (add[0] - 1) * 0.15)          # #1 most added = +3, #20 = +0.15
        if own and own[1] > 0:
            score += min(2.0, own[1] / 5)                         # +10 points of roster % this week = +2
        if jumping(t):
            score += 1.5
        s = sched.get((p['team'], p['pos'])) if sched else None
        if s and s['avg'] and s['avg'] <= 10:
            score += 0.5
        if t and t['recent']:
            score += min(1.0, t['ppr_avg'] / 20)                  # ties go to the player producing more lately
        out = fill_in_for(p, players, q.get('search_rank'))
        rows.append({'key': k, 'name': p['name'], 'pos': p['pos'], 'team': p['team'], 'experts': sorted(experts),
                     'add_rank': add[0] if add else None, 'owned': own, 'trend': t, 'jump': jumping(t),
                     'score': round(score, 2), 'fills_in': out and out.get('full_name'), 'sched': s,
                     'status': q.get('injury_status')})
    rows.sort(key=lambda r: (-r['score'], r['name']))
    return rows


def reason(r, n_outlets):
    bits = []
    if r['experts']:
        bits.append('on **%d of %d** expert lists' % (len(r['experts']), n_outlets))
    if r['add_rank']:
        bits.append('#%d most added on Sleeper' % r['add_rank'])
    if r['owned']:
        bits.append('%g%% rostered on ESPN%s' % (r['owned'][0], ' (+%g)' % r['owned'][1] if r['owned'][1] >= 1 else ''))
    t = r['trend']
    if t and t['recent']:
        if t['snap'] is not None and t['snap_before'] is not None and abs(t['snap'] - t['snap_before']) >= 10:
            bits.append('snaps %d%% → %d%%' % (t['snap_before'], t['snap']))
        elif t['snap'] is not None:
            bits.append('played %d%% of snaps' % t['snap'])
        if r['pos'] in ('WR', 'TE') or (r['pos'] == 'RB' and t['targets'] >= 4):
            if len(t['targets_list']) >= 2:
                bits.append('targets ' + ' → '.join(map(str, t['targets_list'])))
        if r['pos'] in ('RB', 'QB') and t['carries'] >= 5:
            bits.append('%d carries last week' % t['carries'])
        if t['ppr'] > 0:
            bits.append('%.1f pts last week' % t['ppr'])
    if r['fills_in']:
        bits.append('fills in for %s (out)' % r['fills_in'])
    if r['sched'] and r['sched']['avg'] and r['sched']['avg'] <= 10:
        bits.append('easy playoff schedule')
    if r['status'] in ('Questionable', 'Doubtful'):
        bits.append('⚠️ %s' % r['status'].lower())
    return ' · '.join(bits)


def verdict(r, n_outlets):
    e = len(r['experts'])
    if n_outlets and e >= max(3, n_outlets * 0.5) or (r['add_rank'] and r['add_rank'] <= 3 and e >= 2):
        return 'Add everywhere'
    if e >= 2 or (r['add_rank'] and r['add_rank'] <= 10):
        return 'Strong add'
    return 'Worth a look'


def waiver_board(rows, week, n_outlets, sources):
    top = rows[:BOARD_SIZE]
    radar = [r for r in rows if r['jump'] and len(r['experts']) <= 1 and (not r['owned'] or r['owned'][0] < 30)
             and r not in top][:RADAR_SIZE]
    lines = []
    for i, r in enumerate(top, 1):
        lines.append('**%d. %s** (%s, %s) — *%s*\n%s' % (i, r['name'], r['pos'], r['team'], verdict(r, n_outlets), reason(r, n_outlets)))
    if radar:
        lines += ['', '🔍 **Under the radar** (usage jumping, few experts on him yet)']
        lines += ['• **%s** (%s, %s): %s' % (r['name'], r['pos'], r['team'], reason(r, n_outlets)) for r in radar]
    if not top:
        lines.append('No clear pickups found this week.')
    return {'title': '🏈 Waiver board · Week %d' % week, 'description': '\n'.join(lines)[:4000], 'color': 0x2F80ED,
            'footer': {'text': 'Sources: %s · Rostered = %% of ESPN leagues · Not advice' % sources},
            '_card': waiver_card(top[:5], week, n_outlets) if top else None, '_ping': True}


# --- picture cards (house style, cardkit.py) --------------------------------------------------------------------------
VERDICT_COLOR = {'Add everywhere': 'grn', 'Strong add': 'gold', 'Worth a look': ''}


def waiver_card(top, week, n_outlets):
    """Top 5 pickups: rank, name, position · team, verdict, expert count and % rostered."""
    import cardkit as K
    items = []
    for i, r in enumerate(top, 1):
        v = verdict(r, n_outlets)
        bits = []
        if r['experts']:
            bits.append('%d/%d experts' % (len(r['experts']), n_outlets))
        if r['owned']:
            bits.append('%g%% rostered' % r['owned'][0])
        elif r['add_rank']:
            bits.append('#%d most added' % r['add_rank'])
        items.append('<div class="box" style="padding:12px 28px;margin-bottom:10px">'
                     '<div class="big" style="font-size:30px;max-width:560px"><span class="gold m" style="margin-right:18px">%d</span>%s'
                     '<span class="note m" style="margin-left:14px;font-size:20px">%s · %s</span></div>'
                     '<div style="text-align:right"><div class="num m %s" style="font-size:26px">%s</div><div class="note m" style="font-size:18px">%s</div></div></div>'
                     % (i, K.esc(r['name']), K.esc(r['pos']), K.esc(r['team']), VERDICT_COLOR.get(v, ''), K.esc(v.upper()),
                        K.esc(' · '.join(bits))))
    body = ('<div class="row" style="margin-top:18px"><div class="kind">Week %d pickups</div><div class="when">%s</div></div>'
            '<div class="sub" style="margin:6px 0 14px">What the experts and the crowd are adding</div>%s'
            % (week, K.esc('%d expert columns' % n_outlets if n_outlets else ''), ''.join(items)))
    return K.page(body, 'FANTASY FOOTBALL', 'WAIVERS', height=720, foot_left='Full reasons below · not advice',
                  foot_right='Odds & Ends · Fantasy')


def alert_card(rows, when):
    """Inactive alert: up to 5 players ruled out, with who's next up."""
    import cardkit as K
    items = ''.join('<div class="box" style="padding:12px 28px;margin-bottom:10px">'
                    '<div class="big" style="font-size:30px;max-width:600px">%s<span class="note m" style="margin-left:14px;font-size:20px">%s · %s</span></div>'
                    '<div style="text-align:right"><div class="num m red" style="font-size:26px">%s</div><div class="note m" style="font-size:18px">%s</div></div></div>'
                    % (K.esc(q['full_name']), K.esc(q['position']), K.esc(q['team']), K.esc(st.upper()),
                       K.esc('next up: %s' % b if b else '')) for q, st, b in rows[:5])
    more = len(rows) - 5
    body = ('<div class="row" style="margin-top:18px"><div class="kind">%s Central games</div><div class="when">%s</div></div>'
            '<div class="sub" style="margin:6px 0 14px">Check your lineup before kickoff</div>%s'
            % (K.esc(when), K.esc('+%d more below' % more if more > 0 else ''), items))
    return K.page(body, 'FANTASY FOOTBALL', 'INACTIVES', height=200 + 92 * min(len(rows), 5) + 90,
                  foot_left='Injury status from Sleeper', foot_right='Odds & Ends · Fantasy')


# --- inactive alerts --------------------------------------------------------------------------------------------------
def relevant(q, use, last_week):
    """Fantasy-relevant: Sleeper ranks him top 220, or he averaged 8+ PPR points over his last games."""
    if q.get('search_rank') and q['search_rank'] <= 220:
        return True
    p = use.get((norm(q.get('full_name')), team(q.get('team'))))
    t = trend(p, last_week) if p else None
    return bool(t and t['ppr_avg'] >= 8)


def played_lately(q, use, last_week):
    p = use.get((norm(q.get('full_name')), team(q.get('team'))))
    return bool(p and any(w >= last_week - 1 for w in p['weeks']))


def backup(q, players):
    mates = [m for m in players.values() if team(m.get('team')) == team(q.get('team')) and m.get('position') == q.get('position')
             and m.get('full_name') != q.get('full_name') and m.get('injury_status') not in ('Out', 'IR', 'Doubtful', 'PUP', 'Sus')]
    mates.sort(key=lambda m: (m.get('depth_chart_order') or 99, m.get('search_rank') or 9999))
    return mates[0].get('full_name') if mates else None


def alert_slots(gs, now):
    """{kickoff: [teams]} for games kicking off in the next ALERT_LEAD_MIN minutes."""
    slots = {}
    for g in gs:
        k = kickoff(g)
        if k and dt.timedelta(0) < k - now <= dt.timedelta(minutes=ALERT_LEAD_MIN) and not g.get('home_score'):
            slots.setdefault(k, set()).update({team(g['home_team']), team(g['away_team'])})
    return slots


def inactive_alerts(gs, players, use, last_week, now, state):
    """New Out/Doubtful players (and game-time decisions in a slot's first post), one message per kickoff slot."""
    sent = state.setdefault('alerted', {})
    msgs = []
    for k, teams in sorted(alert_slots(gs, now).items()):
        slot = k.isoformat()
        first = slot not in state.setdefault('slots', [])
        out, gtd = [], []
        for pid, q in players.items():
            if team(q.get('team')) not in teams or not relevant(q, use, last_week) or not played_lately(q, use, last_week):
                continue
            st = q.get('injury_status')
            if st in ('Out', 'Doubtful') and sent.get(pid) != '%s|%s' % (slot, st):
                out.append((q, st, pid))
            elif st == 'Questionable' and first:
                gtd.append(q)
        if not out and not (first and gtd):
            continue
        when = k.astimezone(CENTRAL).strftime('%-I:%M %p').replace(':00 ', ' ')
        lines, card_rows = [], []
        for q, st, pid in sorted(out, key=lambda x: x[0].get('search_rank') or 9999):
            b = backup(q, players)
            card_rows.append((q, st, b))
            lines.append('🚫 **%s** (%s, %s) is **%s**%s' % (q['full_name'], q['position'], q['team'], st.upper(),
                                                             ' → next up: **%s**' % b if b else ''))
            sent[pid] = '%s|%s' % (slot, st)
        if gtd:
            lines += ['', '⚠️ **Game-time decisions** (questionable): ' +
                      ', '.join('%s (%s, %s)' % (q['full_name'], q['position'], q['team'])
                                for q in sorted(gtd, key=lambda q: q.get('search_rank') or 9999)[:15])]
        state['slots'].append(slot)
        state['slots'] = state['slots'][-60:]
        msgs.append({'title': '🚨 Inactive alert · %s Central games' % when, 'description': '\n'.join(lines)[:4000],
                     'color': 0xED4245, 'footer': {'text': 'Injury status from Sleeper · check your lineup before kickoff'},
                     '_card': alert_card(card_rows, when) if card_rows else None, '_ping': bool(card_rows)})
    return msgs


# --- Discord ----------------------------------------------------------------------------------------------------------
ROLE_NAME = '🔔 Fantasy Football'


def bot(env=os.environ):
    """(api, guild id, channels) for the Odds & Ends server through the bot, or (None, None, []) without a token."""
    if not env.get('DISCORD_BOT_TOKEN'):
        return None, None, []
    from layout import Discord
    api = Discord(env['DISCORD_BOT_TOKEN'])
    found = (None, [])
    for g in api('GET', '/users/@me/guilds'):
        chans = api('GET', '/guilds/%s/channels' % g['id'])
        if channel(chans):
            return api, g['id'], chans
        found = found[0] and found or (g['id'], chans)
    return api, found[0], found[1]


def channel(chans):
    from practice_channel import find
    return find(chans, 'fantasy-football') or find(chans, 'fantasy-waivers')


def webhook_url(env=os.environ, conn=None):
    """The channel's webhook: the secret, else the bot looks up #fantasy-football and uses that channel's webhook."""
    if env.get('DISCORD_FANTASY_WEBHOOK'):
        return env['DISCORD_FANTASY_WEBHOOK']
    api, gid, chans = conn or bot(env)
    ch = channel(chans) if api else None
    if not ch:
        return None
    hooks = [h for h in api('GET', '/channels/%s/webhooks' % ch['id']) if h.get('token')]
    return 'https://discord.com/api/webhooks/%s/%s' % (hooks[0]['id'], hooks[0]['token']) if hooks else None


def ping_role(env, state, conn=None):
    """Role id for 🔔 Fantasy Football pings: the FANTASY_ROLE_ID variable, else the role the bot made (it creates it
    once, mentionable, and gives it to the owner, STATUS_PING_USER_ID or the server owner). None if anything fails."""
    rid = (env.get('FANTASY_ROLE_ID') or '').strip()
    if rid.isdigit():
        return rid
    api, gid, _ = conn or bot(env)
    if not api:
        return None
    try:
        roles = {r['id']: r for r in api('GET', '/guilds/%s/roles' % gid)}
        rid = state.get('role_id') if state.get('role_id') in roles else next(
            (i for i, r in roles.items() if norm(r['name']) == norm(ROLE_NAME)), None)
        if not rid:
            rid = api('POST', '/guilds/%s/roles' % gid, {'name': ROLE_NAME, 'mentionable': True, 'permissions': '0',
                                                         'color': 0x2F80ED})['id']
            print('Created the %s role.' % ROLE_NAME)
        if not state.get('role_given'):
            owner = (env.get('OWNER_ID') or '').strip() or str(api('GET', '/guilds/%s' % gid).get('owner_id') or '')
            if owner:
                api('PUT', '/guilds/%s/members/%s/roles/%s' % (gid, owner, rid))
                state['role_given'] = owner
        state['role_id'] = rid
        return rid
    except (RuntimeError, KeyError, TypeError, urllib.error.URLError, OSError) as e:
        print('ping role unavailable: %s' % str(e)[:160])
        return None


def payload(embed, role=None):
    e = {k: v for k, v in embed.items() if not k.startswith('_')}
    m = {**WHO, 'embeds': [e], 'allowed_mentions': {'parse': []}}
    if role and embed.get('_ping'):
        m['content'] = '<@&%s>' % role
        m['allowed_mentions'] = {'parse': [], 'roles': [role]}
    return m


def post(url, embed, role=None, opener=urllib.request.urlopen, cards=None):
    """Posts with the picture card when pictures are on (DISCORD_PICK_IMAGES) and Chrome renders it; else plain text."""
    import cardkit as K
    m = payload(embed, role)
    if embed.get('_card') and (K.enabled() if cards is None else cards):
        name = 'fantasy-%s.png' % ('alert' if '🚨' in embed.get('title', '') else 'board')
        with_pic, files = K.with_card(m, 0, embed['_card'], name, height=_card_height(embed['_card']))
        if files and K.post_files(url, with_pic, files, ua='OddsAndEnds-fantasy'):
            return True
    body = json.dumps(m).encode()
    req = urllib.request.Request(url + '?wait=true', data=body, method='POST',
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'OddsAndEnds-fantasy'})
    try:
        with opener(req, timeout=20) as r:
            return r.status < 300
    except urllib.error.HTTPError as e:
        print('Discord %d on fantasy post' % e.code)
        return False


def _card_height(page):
    m = re.search(r'\.card\{width:\d+px;height:(\d+)px', page)
    return int(m.group(1)) if m else 560


# --- run --------------------------------------------------------------------------------------------------------------
def board_due(now, week, state, mode):
    c = now.astimezone(CENTRAL)
    if mode == 'now':
        return True
    return week is not None and state.get('board_week') != week and c.weekday() == BOARD_DAY and c.hour >= BOARD_HOUR


def build_boards(now, season, gs, stats, snaps, week, log=print, get_j=get_json, get_raw=fetch, players=None):
    """(waiver embed, schedule embed or None, info) for `week`."""
    use = usage(stats, snaps, season)
    last = max((w for p in use.values() for w in p['weeks']), default=0)
    per, ranks = allowed(stats, season)
    weeks = [w for w in playoff_weeks() if w >= week]
    sched = playoff_schedules(gs, ranks, weeks) if weeks and ranks else {}
    used, problems = ['nflverse usage'], []
    try:
        players = players if players is not None else sleeper_players(now, get_j)
    except (urllib.error.URLError, OSError, ValueError) as e:
        players = {}
        problems.append('Sleeper players (%s)' % type(e).__name__)
    try:
        adds = trending(get_j)
        used.append('Sleeper most-added')
    except (urllib.error.URLError, OSError, ValueError) as e:
        adds = []
        problems.append('Sleeper trending (%s)' % type(e).__name__)
    try:
        owned = espn_owned(season, get_j)
        used.append('ESPN roster %') if owned else problems.append('ESPN roster % (empty)')
    except (urllib.error.URLError, OSError, ValueError) as e:
        owned = {}
        problems.append('ESPN roster %% (%s)' % type(e).__name__)
    cols, feeds_ok, feeds = find_columns(week, now, get_raw, log)
    cols.sort(key=lambda c: 'news.google.' in c['link'])                 # real article links first
    cols = merge_outlets([read_column(c, get_raw) for c in cols[:MAX_ARTICLES]])
    outlets = sorted({c['outlet'] for c in cols})
    names = {k[0] for k in use} | {norm(q.get('full_name')) for q in players.values() if q.get('full_name')}
    ment = mentions(cols, names)
    if outlets:
        used.append('%d expert columns' % len(outlets))
    rows = candidates(use, players, owned, adds, ment, last, sched)
    board = waiver_board(rows, week, len(outlets), ', '.join(used))
    sboard = schedule_board(sched, weeks) if sched else None
    info = {'week': week, 'last_stats_week': last, 'feeds_read': '%d/%d' % (feeds_ok, feeds), 'columns': len(cols),
            'columns_read_in_full': sum(1 for c in cols if c.get('read')), 'outlets': outlets, 'candidates': len(rows),
            'source_problems': problems, 'top': [(r['name'], r['score'], len(r['experts']), r['add_rank']) for r in rows[:BOARD_SIZE]]}
    return board, sboard, info


def main(env=os.environ, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    mode = (env.get('MODE') or 'run').lower()
    state = load(STATE, {})
    try:
        games = get_csv(NFLVERSE + 'schedules/games.csv')
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(json.dumps({'posted': 0, 'errors': ['nflverse schedule unavailable: %s' % type(e).__name__]}))
        return 1
    season, gs = season_games(games, now)
    week = upcoming_week(gs, now)
    report = {'mode': mode, 'season': season, 'week': week, 'posted': 0, 'errors': []}
    conn = bot(env) if mode != 'preview' and not env.get('DISCORD_FANTASY_WEBHOOK') else (None, None, [])
    url = None if mode == 'preview' else webhook_url(env, conn if conn[0] else None)
    if mode != 'preview' and not url:
        print('[no webhook] set DISCORD_FANTASY_WEBHOOK or let the bot see #fantasy-football')
    embeds = []
    need_board = board_due(now, week, state, mode) or mode == 'preview'
    need_alerts = bool(alert_slots(gs, now)) or mode == 'preview'
    if not (need_board or need_alerts):
        print(json.dumps({**report, 'note': 'nothing due'}))
        return 0
    try:
        stats = get_csv(NFLVERSE + 'stats_player/stats_player_week_%d.csv' % season)
        snaps = get_csv(NFLVERSE + 'snap_counts/snap_counts_%d.csv' % season)
    except (urllib.error.URLError, OSError, ValueError) as e:
        report['errors'].append('nflverse stats unavailable: %s' % type(e).__name__)
        print(json.dumps(report))
        return 1
    use = usage(stats, snaps, season)
    last = max((w for p in use.values() for w in p['weeks']), default=0)
    if need_alerts:
        try:
            players = sleeper_players(now, max_age=dt.timedelta(minutes=45))
        except (urllib.error.URLError, OSError, ValueError) as e:
            players = {}
            report['errors'].append('Sleeper statuses unavailable: %s' % type(e).__name__)
        alerts = inactive_alerts(gs, players, use, last, now, state) if players else []
        report['alerts'] = len(alerts)
        embeds += [('alert', a) for a in alerts]
    if need_board and week:
        board, sboard, info = build_boards(now, season, gs, stats, snaps, week)
        report['board'] = info
        embeds.append(('board', board))
        if sboard:
            embeds.append(('schedule', sboard))
    role = ping_role(env, state, conn if conn[0] else None) if mode != 'preview' and any(e.get('_ping') for _, e in embeds) else None
    for kind, e in embeds:
        if mode == 'preview':
            print('\n=== %s ===\n%s\n%s\n[%s]%s' % (kind, e['title'], e['description'], e.get('footer', {}).get('text'),
                                                  ' [+ picture card]' if e.get('_card') else ''))
            continue
        ok = bool(url) and post(url, e, role)
        report['posted'] += ok
        if not ok:
            report['errors'].append('%s not delivered' % kind)
    if mode != 'preview':
        if any(k == 'board' for k, _ in embeds) and not any('board' in x for x in report['errors']):
            state['board_week'] = week
        save(STATE, state)
    print(json.dumps(report, default=str))
    return 1 if report['errors'] else 0


if __name__ == '__main__':
    sys.exit(main())
