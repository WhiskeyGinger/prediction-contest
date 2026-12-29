"""🩺 Odds & Ends health check: is every scanner running like it's supposed to?

Started every hour by the starter (starter.py, :22 slot). Posts to a private #system-status channel through a webhook:
  * one 🩺 status board, edited in place every hour: every scanner plus the system checks below;
  * one ⚠️ alert when something breaks (pings the owner) and one ✅ when it recovers. Nothing repeats;
  * one ☀️ morning briefing at 8 AM Central (results, uptime, anything waiting on the owner).

Scanner checks (GitHub Actions runs): missed runs, failed runs, stuck runs, watchers that stopped, and the newest
finished run's log for Discord delivery errors (a green run that posted nothing). A scanner that missed its run or
failed is restarted once per problem (🔁), so a dropped GitHub schedule fixes itself.
System checks: the Kalshi Discord boards actually updating (🏆 leaderboard, practice scoreboards, track record,
whale board, pick sheet), starter-token expiry, GitHub minutes used on the private Kalshi repo, Odds API credits, data freshness,
outside services (Kalshi, Odds API, ESPN, SEC, GeckoTerminal...), the Cloudflare Workers and the 5-minute watchdog
(checked from outside Cloudflare), the Discord bot's permissions and channels, and channels that went quiet too long.
It never changes a scanner's code, settings or Discord; the only action it takes is starting a missed run.

Secrets: STARTER_TOKEN (Actions read & write; Contents read and Pull requests read on Kalshi-Formula-6 unlock the
Kalshi data in the briefing), STATUS_WEBHOOK_URL, DISCORD_BOT_TOKEN (already set for the contest).
Variables (optional): STATUS_PING_USER_ID (your Discord user id), STATUS_MINUTES_LIMIT (default 2000),
STATUS_AUTO_RESTART (default on). State lives in .state/health.json (Actions cache).
"""
import datetime as dt
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

OWNER = 'WhiskeyGinger'
CENTRAL = ZoneInfo('America/Chicago')
STATE = Path('.state/health.json')
WEEKDAYS = (0, 1, 2, 3, 4)
ALL = None
UA = 'OddsAndEnds-health'
GH = 'https://api.github.com'
DISCORD_API = 'https://discord.com/api/v10'
USERNAME = 'Odds & Ends | System Status'

# (name, repo, workflow file, days, active hours Central [start, end), max hours without a run, long_runner, restartable)
# A check only counts while its scanner is supposed to be running: from start+max_gap to end+max_gap.
# long_runner: a run still in progress counts as healthy (watchers that stay on for hours).
CHECKS = [
    ('⏱️ Starter (cron-job.org)', 'prediction-contest', 'starter.yml', ALL, (0, 24), 0.75, False, False),
    ('📈 Kalshi main scan', 'Kalshi-Formula-6', 'unified-research.yml', ALL, (0, 24), 3.75, False, True),
    ('⏰ Kalshi pre-game check', 'Kalshi-Formula-6', 'pregame.yml', ALL, (10, 22), 1.75, False, True),
    ('🐸 Meme radar', 'meme-radar', 'radar.yml', ALL, (0, 24), 1.5, True, True),
    ("🏈 NFL pick'em", 'prediction-contest', 'nfl-pickem.yml', ALL, (0, 24), 2.75, False, True),
    ('🔥 Crunch time', 'prediction-contest', 'crunch.yml', ALL, (10, 23), 1.75, True, True),
    ("🏆 Pick'em polls", 'prediction-contest', 'contest.yml', ALL, (10, 23), 0.75, False, True),
    ('🏛️ Insider buys', 'insider-buys', 'insider-buys.yml', WEEKDAYS, (6, 17.5), 1.75, False, True),  # last start ~5:22 PM
    ('🏛️ Congress trades', 'congress-trades', 'congress-trades.yml', WEEKDAYS, (7, 17.5), 2.75, False, True),  # last start ~5:37 PM
    ('🎮 Free games', 'free-game-alerts', 'free-games.yml', ALL, (0, 24), 3.5, False, True),
    ('🎰 Lottery value', 'lottery-value', 'lottery.yml', ALL, (0, 24), 26, False, True),
    ('🏈 Team tracker', 'team-tracker', 'tracker.yml', ALL, (0, 24), 12, True, True),
    # meme-radar side scanners (added 2026-12-06). Started after each radar run (cult: daily, by the starter at 9:52 AM).
    ('🧠 Smart money', 'meme-radar', 'smart.yml', ALL, (0, 24), 2.5, False, True),
    ('🕵️ Rug intel', 'meme-radar', 'wallets.yml', ALL, (0, 24), 2.5, False, True),
    ("🔭 Mitch's trench test", 'meme-radar', 'mitch.yml', ALL, (0, 24), 2.5, True, True),
    ('🗿 Cult coins', 'meme-radar', 'cult.yml', ALL, (0, 24), 26, False, True),
    # Private paper tests (added 2026-12-28): start with each hourly radar run and stay on ~1 h.
    ('📉 Bonded Dip test', 'meme-radar', 'bonddip.yml', ALL, (0, 24), 2.5, True, True),
    ('📊 Chart Filter test', 'meme-radar', 'chartfilter.yml', ALL, (0, 24), 2.5, True, True),
    # Added 2026-12-29: the lab replay (daily, 3:37 AM Central) and the Burner tracer (starts with each radar run).
    ('🧪 Strategy lab replay', 'meme-radar', 'replay.yml', ALL, (0, 24), 26, False, True),
    ('🕵️ Burner tracer', 'meme-radar', 'burners.yml', ALL, (0, 24), 2.5, False, True),
    # Owner's private assistant (added 2026-12-06): started in every slot, each run stays on ~13.5 min.
    ('🤖 Personal assistant', 'prediction-contest', 'assistant.yml', ALL, (0, 24), 0.75, True, True),
    # 🥃 Whisk3y bot (added 2026-12-07, private): started in every slot, each run stays on ~13.5 min.
    ('🥃 Whisk3y bot', 'prediction-contest', 'whisk3y-bot.yml', ALL, (0, 24), 0.75, True, True),
    # 📒 Track record page (added 2026-12-07): rebuilt hourly (published only when RECORD_PUBLISH=on).
    ('📒 Track record', 'prediction-contest', 'record.yml', ALL, (0, 24), 1.75, False, True),
    # 🏈 Fantasy football (added 2026-12-06, private): started every 15 min 7 AM-10 PM.
    ('🏈 Fantasy football', 'prediction-contest', 'fantasy.yml', ALL, (7, 23), 0.75, False, True),
]
REPOS = sorted({c[1] for c in CHECKS})

# Signs in a finished run's log that Discord did not get the message (test steps are skipped).
DELIVERY_PATTERNS = [
    (re.compile(r'Discord (4\d\d|5\d\d)\b'), 'Discord refused a message (%s)'),
    (re.compile(r'discord error \w+ (\d{3})'), 'Discord refused a message (%s)'),
    (re.compile(r"'delivered': False|\"delivered\": false"), 'a message was not delivered'),
    (re.compile(r'\[no webhook\]'), 'its Discord webhook secret is missing'),
    (re.compile(r'"errors": \[(?!\])'), 'the scanner reported errors'),
    (re.compile(r"'reason': 'error_(\w+)'"), 'a Discord step crashed (%s)'),
    (re.compile(r'^Traceback \(most recent call last\)', re.M), 'the script crashed (Python error)'),
    # Pick'em lost its saved standings: every run then posts nothing until they are restored (added 2026-12-14).
    (re.compile(r'"warnings": \[[^\]]*No saved standings found'), 'its saved standings are missing, so no polls are posted'),
]

# Outside services: (name, url, what it feeds). Up = answered with a status below 500 within 12 s.
SERVICES = [
    ('Kalshi', 'https://api.elections.kalshi.com/trade-api/v2/exchange/status', 'Kalshi scanner'),
    ('The Odds API', 'https://api.the-odds-api.com/v4/sports', 'Kalshi scanner'),
    ('Open-Meteo', 'https://api.open-meteo.com/v1/forecast?latitude=41.88&longitude=-87.63&hourly=temperature_2m&forecast_days=1', 'Kalshi weather'),
    ('ESPN', 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard', "Pick'em, crunch time, team tracker"),
    ('GeckoTerminal', 'https://api.geckoterminal.com/api/v2/networks?page=1', 'Meme radar'),
    ('RugCheck', 'https://api.rugcheck.xyz/v1/stats/recent', 'Meme radar'),
    ('Polymarket', 'https://data-api.polymarket.com/v2/leaderboard?category=sports&time_period=day&limit=1', 'Kalshi 🧠 sharp bettors'),
    ('Jupiter', 'https://lite-api.jup.ag/swap/v1/quote?inputMint=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
                '&outputMint=So11111111111111111111111111111111111111112&amount=1000000', 'Meme 🤖 bot dry run'),
    ('/rugcheck command', 'https://rug-intel.sphelps693.workers.dev/', 'Discord /rugcheck (Cloudflare worker)'),
    ('SEC EDGAR', 'https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=4&count=1&output=atom', 'Insider buys'),
    ('House disclosures', 'https://disclosures-clerk.house.gov/', 'Congress trades'),
    ('Yahoo Finance', 'https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=1d&interval=1d', 'Insider buys, Congress trades'),
    ('GamerPower', 'https://www.gamerpower.com/api/giveaways?platform=pc', 'Free games'),
    ('Epic Games', 'https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions', 'Free games'),
    ('Mega Millions', 'https://www.megamillions.com/', 'Lottery value'),
    ('Claude API', 'https://api.anthropic.com/v1/models', 'Your personal assistant'),
    ('Sleeper', 'https://api.sleeper.app/v1/state/nfl', 'Fantasy football'),
]
# Private test scanners: on the owner's 🩺 board, but never counted on the members' 📊 Live dashboard.
PRIVATE_CHECKS = {"🏈 NFL pick'em", '🧠 Smart money', '🕵️ Rug intel', "🔭 Mitch's trench test", '🗿 Cult coins', '🤖 Personal assistant',
                  '🏈 Fantasy football', '🥃 Whisk3y bot', '📒 Track record',
                  '📉 Bonded Dip test', '📊 Chart Filter test', '🧪 Strategy lab replay', '🕵️ Burner tracer'}
STATUS_PAGES = [('GitHub', 'https://www.githubstatus.com/api/v2/status.json'),
                ('Discord', 'https://discordstatus.com/api/v2/status.json')]

# Discord: channels that must exist, and what the bot needs where it posts itself (the rest post through webhooks).
# insider-buys, congress-trades, free-games, lottery-value and dashboard no longer exist on the server (Dec 21 snapshot).
EXPECTED_CHANNELS = ['crunch-time', "pick'em-contest", 'live-scores', 'weekly-recap',
                     # other public channels a scanner or the Whisk3y bot feeds (added 2026-12-08; trimmed 2026-12-13 to the
                     # server snapshot: daily-summary, sharp-bettors, smart-trades and call-check are private now, pump-feed is gone)
                     'graduates', 'rug-wallets', 'smart-money', 'proven-creators', 'support', 'learn', 'ask-barkeep', 'league',
                     # 🏆 Performance Center (added 2026-12-15): performance.py posts there itself, through the bot
                     'daily-recap', 'weekly-performance']   # private ones are invisible to the bot
P = {'VIEW': 1 << 10, 'SEND': 1 << 11, 'EMBED': 1 << 14, 'ATTACH': 1 << 15, 'HISTORY': 1 << 16, 'POLLS': 1 << 49, 'ADMIN': 1 << 3,
     'THREADS': 1 << 35, 'SEND_THREADS': 1 << 38}
BOT_NEEDS = {'VIEW', 'SEND', 'EMBED', 'ATTACH', 'HISTORY'}
# Pick'em polls are posted by the bot; crunch-time alerts come through a webhook and the bot only opens a thread under
# them (game-final updates), so there it needs thread permissions, not Send Messages.
BOT_CHANNELS = {"pick'em-contest": BOT_NEEDS | {'POLLS'}, 'crunch-time': {'VIEW', 'HISTORY', 'THREADS', 'SEND_THREADS'},
                'dashboard': {'VIEW', 'SEND', 'EMBED', 'HISTORY'},
                'daily-recap': {'VIEW', 'SEND', 'EMBED', 'HISTORY'}, 'weekly-performance': {'VIEW', 'SEND', 'EMBED', 'HISTORY'}}

TOKEN_WARN_DAYS = 14
CREDITS_WARN, CREDITS_BAD = 4000, 2000
FRESHNESS = [('Kalshi research data', 'Kalshi-Formula-6', 'research-data', 4.5),
             ('Meme radar scoreboard', 'meme-radar', 'radar-data', 7.5)]
# Scanners the owner has put on hold: their checks show as paused instead of alerting (owner 2026-12-20: Kalshi on hold
# to concentrate on crypto; its channels are hidden). Remove the repo from this dict to turn the checks back on.
PAUSED = {'Kalshi-Formula-6': 'on hold (owner, Dec 20): no scans, no posts'}
GAME_READY = (50, 40)      # Kalshi practice versions: settled trades, closing-price checks (shadow.READY)
WEATHER_READY = (150, 100)


# --- small helpers ------------------------------------------------------------------------------------------------
def stamp(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def ago(hours, suffix=True):
    m = int(round(hours * 60))
    text = '%d min' % m if m < 90 else '%.1f h' % (m / 60) if m < 48 * 60 else '%d days' % (m // 1440)
    return text + (' ago' if suffix else '')


def norm(name):
    return (name or '').replace('’', "'").lower()


def norm_channel(name):
    """Channel name without its emoji prefix or punctuation: '🏆┃pick’em-contest' -> 'pickem-contest'."""
    n = (name or '').split('┃')[-1].lower()
    return re.sub(r'[^a-z0-9-]', '', n).strip('-')


# Emojis plus the decoration around them (┃ ━━ ▸ arrows, variation selectors, keycaps, flags). Owner, 2026-12-18:
# no emojis in channel or category names, they make it hard to read what a channel or section is.
_DECOR = re.compile('[\U0001F000-\U0001FAFF\U000E0000-\U000E007F\u2190-\u21FF\u2300-\u23FF\u2460-\u27BF'
                    '\u2900-\u297F\u2B00-\u2BFF\u3030\u303D\u3297\u3299\uFE0E\uFE0F\u200D\u20E3\u2122\u2139'
                    '\u00B7\u2022\u2219\u22C5\u30FB\uFE31\uFF5C\uFF65]')


def plain_name(name, kind=0):
    """Name without emojis or decoration. Text/announcement/forum channels (kind 0, 5, 15): Discord's lowercase-dash
    form ('🏆┃pick’em-contest' -> 'pick’em-contest'). Categories and voice channels keep their case and spaces
    ('━━ 📌 START HERE ━━' -> 'START HERE'). '' when nothing readable is left."""
    n = _DECOR.sub(' ', name or '')
    if kind in (0, 5, 15):
        n = re.sub(r'[\s-]+', '-', n.strip().lower())
        return n.strip('-_')
    return re.sub(r'\s+', ' ', n).strip(' -_·|')


def section_key(name):
    """Category name for matching, the same with or without emojis: '━━ 🛠️ ADMIN ━━' and 'ADMIN' -> 'admin'."""
    return re.sub(r'[^a-z0-9]', '', plain_name(name, 4).lower())


def find_section(chans, name):
    """The category named name (an exact match first, then emojis and decoration ignored), or None."""
    cats = [c for c in chans if c.get('type') == 4]
    key = section_key(name)
    return (next((c for c in cats if c.get('name') == name), None)
            or next((c for c in cats if section_key(c.get('name')) == key), None))


class Http:
    """GitHub / web requests. Never raises: returns (status, body_bytes, headers); status None = no answer."""
    def __init__(self, token='', opener=urllib.request.urlopen):
        self.token, self.opener, self.token_expiry = token, opener, None

    def __call__(self, url, method='GET', body=None, headers=None, auth=None, timeout=20):
        h = {'User-Agent': UA}
        h.update(headers or {})
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None, headers=h)
        if body is not None:
            req.add_header('Content-Type', 'application/json')
        if auth:
            req.add_unredirected_header('Authorization', auth)   # never forwarded to a redirect (signed log URLs)
        try:
            with self.opener(req, timeout=timeout) as r:
                data, hdrs, status = r.read(), dict(r.headers), r.status
        except urllib.error.HTTPError as e:
            data, hdrs, status = e.read() if hasattr(e, 'read') else b'', dict(e.headers or {}), e.code
        except (urllib.error.URLError, OSError, ValueError):
            return None, b'', {}
        exp = {k.lower(): v for k, v in hdrs.items()}.get('github-authentication-token-expiration')
        if exp and url.startswith(GH):
            self.token_expiry = exp
        return status, data, hdrs

    def gh(self, path, method='GET', body=None, raw=False):
        status, data, _ = self(GH + path, method, body, auth=('Bearer ' + self.token) if self.token else None,
                               headers={'Accept': 'application/vnd.github.raw+json' if raw else 'application/vnd.github+json',
                                        'X-GitHub-Api-Version': '2022-11-28'})
        if raw:
            return status, data
        try:
            return status, json.loads(data.decode()) if data else {}
        except ValueError:
            return status, {}


# --- scanner checks -----------------------------------------------------------------------------------------------
def active(check, now):
    """Is this scanner supposed to have run within its max gap right now?"""
    days, (start, end), gap = check[3], check[4], check[5]
    if (start, end) == (0, 24) and days is None:
        return True
    c = now.astimezone(CENTRAL)
    for back in (0, 1):                               # a window that started late yesterday can still be open
        d = c - dt.timedelta(days=back)
        if days is not None and d.weekday() not in days:
            continue
        h = (c - d.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 3600
        if start + gap <= h <= end + gap:
            return True
    return False


def judge(check, runs, now):
    """(status, line, kind) from the newest runs (newest first). status: ok / bad / off; kind: why it's bad."""
    gap, long_runner = check[5], check[6]
    on = active(check, now)
    if runs is None:
        return 'bad', "couldn't read its runs from GitHub", 'unreadable'
    if not runs:
        return ('bad' if on else 'off'), 'no runs yet', 'missed'
    running = [r for r in runs if r['status'] == 'in_progress']
    if running:
        age = (now - stamp(running[0]['created_at'])).total_seconds() / 3600
        if long_runner or age <= 1:
            return 'ok', 'running now (started %s)' % ago(age), None
        return 'bad', 'stuck: started %s and still not finished' % ago(age), 'stuck'
    latest = runs[0]
    age = (now - stamp(latest['created_at'])).total_seconds() / 3600
    if latest['status'] != 'completed':                # queued / waiting, nothing running
        if age > 0.5:
            return 'bad', 'stuck in the queue for %s' % ago(age, False), 'stuck'
        return 'ok', 'starting now', None
    if latest.get('conclusion') == 'failure':
        return 'bad', 'last run FAILED (%s)' % ago(age), 'failed'
    if long_runner:
        age = min(age, (now - stamp(latest['updated_at'])).total_seconds() / 3600)   # counts until the watcher ended
    if on and age > gap:
        return 'bad', 'no run for %s (expected every %s)' % (ago(age, False), ago(gap, False)), 'missed'
    return ('ok' if on else 'off'), 'last run %s' % ago(age), None


def runs_for(http, repo, file, per_page=8):
    status, data = http.gh('/repos/%s/%s/actions/workflows/%s/runs?per_page=%d' % (OWNER, repo, file, per_page))
    return data.get('workflow_runs', []) if status == 200 else None


def run_log(http, repo, run_id):
    """Plain-text log of every job in a run (test steps removed), or None."""
    status, data = http.gh('/repos/%s/%s/actions/runs/%s/jobs?per_page=20' % (OWNER, repo, run_id))
    if status != 200:
        return None
    parts = []
    for job in data.get('jobs', []):
        s, body, _ = http(GH + '/repos/%s/%s/actions/jobs/%s/logs' % (OWNER, repo, job['id']), auth='Bearer ' + http.token,
                          headers={'Accept': 'application/vnd.github+json'}, timeout=60)
        if s == 200:
            parts.append(body.decode('utf-8', 'replace'))
    return strip_tests('\n'.join(parts)) if parts else None


def strip_tests(log):
    """Drop the output of test steps: tests print expected errors on purpose."""
    keep, skip = [], False
    for line in log.splitlines():
        if '##[group]Run ' in line:
            skip = 'unittest' in line or 'pytest' in line
        line = re.sub(r'^\S+Z ', '', line)
        if not skip and not line.startswith('AUDIT_JSON'):     # the read-only server audit lists 404s on purpose
            keep.append(line)
    return '\n'.join(keep)


def delivery_issues(log):
    found = []
    for rx, text in DELIVERY_PATTERNS:
        m = rx.search(log)
        if m:
            found.append(text % m.group(1) if '%s' in text else text)
    return found


def odds_credits(log):
    hits = re.findall(r'"remaining":\s*(\d+)', log or '')
    return int(hits[-1]) if hits else None


BOARDS = [('practice_leaderboard', '🏆 practice leaderboard'), ('practice_board', '🧪 practice scoreboards'),
          ('record_board', '📊 track record'), ('whale_board', '🐋 whale board'), ('pickem', "🏈 NFL pick sheet")]
BOARD_OK_REASONS = ('unchanged', 'duplicate', 'no_games', 'waiting_for_pinnacle',   # nothing new to post is fine
                    'channel_removed')   # its channel was deleted on purpose (Kalshi-Formula-6 discord_notify.channel_removed)
BOARD_MAX_HOURS = 7.5      # two missed main scans


def board_results(log):
    """{board type: [(ok, reason, test)]} from the Kalshi main scan's 'Discord {...}' lines."""
    import ast
    out = {}
    for m in re.finditer(r'^Discord (\{.*\})\s*$', log or '', re.M):
        try:
            d = ast.literal_eval(m.group(1))
        except (ValueError, SyntaxError):
            continue
        if d.get('type') in dict(BOARDS):
            why = d.get('reason') or d.get('board')          # the pick sheet reports its result as 'board'
            ok = bool(d.get('sent')) or why in BOARD_OK_REASONS
            out.setdefault(d['type'], []).append((ok, why or ('edited' if d.get('edited') else 'error'), d.get('test')))
    return out


def boards_row(state, now):
    """Are the Kalshi Discord boards (🏆 leaderboard, practice scoreboards, track record, whale board, pick sheet) updating?"""
    b = state.get('boards') or {}
    if not b:
        return 'off', 'not checked yet (comes from the next Kalshi main scan)'
    problems, fine = [], []
    for key, label in BOARDS:
        info = b.get(key)
        if not info:
            problems.append('%s missing from the last scan' % label)
            continue
        if info.get('failed'):
            problems.append('%s not updating (%s)' % (label, info['failed']))
            continue
        age = (now - stamp(info['ok_at'])).total_seconds() / 3600
        if age > BOARD_MAX_HOURS:
            problems.append('%s last updated %s' % (label, ago(age)))
        else:
            fine.append(label)
    if problems:
        return 'bad', '; '.join(problems)
    gone = [label for key, label in BOARDS if b[key].get('removed')]
    if gone:
        return 'ok', 'all %d boards updating; %s channel deleted, not posting' % (len(BOARDS) - len(gone), ' and '.join(gone))
    lb = b['practice_leaderboard']
    return 'ok', '🏆 leaderboard updated %s; all %d boards updating' % (ago((now - stamp(lb['ok_at'])).total_seconds() / 3600), len(BOARDS))


def record_boards(state, log, now):
    found = board_results(log)
    boards = state.setdefault('boards', {})
    for key, _ in BOARDS:
        rows = found.get(key)
        if not rows:
            continue
        bad = ['%s%s' % (r[1], ' for ' + r[2] if r[2] else '') for r in rows if not r[0]]
        info = boards.get(key, {})
        if bad:
            info['failed'] = ', '.join(bad)[:120]
        else:
            info.pop('failed', None); info['ok_at'] = now.isoformat()
        info['removed'] = all(r[1] == 'channel_removed' for r in rows)
        boards[key] = info


# --- system checks ------------------------------------------------------------------------------------------------
def parse_expiry(text):
    if not text:
        return None
    t = text.strip().replace(' UTC', ' +0000')
    for fmt in ('%Y-%m-%d %H:%M:%S %z', '%Y-%m-%dT%H:%M:%S%z'):
        try:
            return dt.datetime.strptime(t, fmt)
        except ValueError:
            continue
    return None


def token_row(http, now):
    exp = parse_expiry(http.token_expiry)
    if not http.token:
        return 'bad', 'STARTER_TOKEN is missing'
    if exp is None:
        return 'ok', 'starter token: no expiry date reported'
    days = (exp - now).total_seconds() / 86400
    when = exp.astimezone(CENTRAL).strftime('%b %-d, %Y')
    if days <= 0:
        return 'bad', 'starter token EXPIRED on %s: scanners will stop starting. Make a new one.' % when
    if days <= TOKEN_WARN_DAYS:
        return 'warn', 'starter token expires in %d days (%s). Renew it in GitHub.' % (math.ceil(days), when)
    return 'ok', 'starter token good until %s' % when


def minutes_row(http, now, state, limit):
    """GitHub minutes used this month by the private Kalshi repo (public repos are free)."""
    c = now.astimezone(dt.timezone.utc)
    month = c.strftime('%Y-%m')
    cache = state.get('minutes', {})
    if cache.get('month') != month:
        cache = {'month': month, 'runs': {}}
    runs, page = cache['runs'], 1
    while page <= 10:
        status, data = http.gh('/repos/%s/Kalshi-Formula-6/actions/runs?per_page=100&page=%d&created=%%3E%%3D%s-01'
                               % (OWNER, page, month))
        if status != 200:
            state['minutes'] = cache
            return ('warn', "couldn't read Kalshi run times") if not runs else _minutes_line(runs, c, limit)
        batch = data.get('workflow_runs', [])
        for r in batch:
            rid = str(r['id'])
            if r['status'] != 'completed' or rid in runs:
                continue
            s, t = http.gh('/repos/%s/Kalshi-Formula-6/actions/runs/%s/timing' % (OWNER, rid))
            billed = sum(v.get('total_ms', 0) for v in (t.get('billable') or {}).values()) if s == 200 else 0
            if not billed:
                billed = t.get('run_duration_ms') or ((stamp(r['updated_at']) - stamp(r['run_started_at'] or r['created_at'])).total_seconds() * 1000)
            runs[rid] = math.ceil(billed / 60000)
        if len(batch) < 100:
            break
        page += 1
    state['minutes'] = cache
    return _minutes_line(runs, c, limit)


def minutes_paused(row):
    """Only the Kalshi repo uses paid minutes, so while Kalshi is on hold a high count is nothing to fix: show it as paused."""
    if 'Kalshi-Formula-6' in PAUSED and row[0] in ('warn', 'bad'):
        return 'off', row[1].split('. ')[0] + '. Kalshi ' + PAUSED['Kalshi-Formula-6']
    return row


def _minutes_line(runs, c, limit):
    used = sum(runs.values())
    day = c.day + c.hour / 24
    days_in_month = (dt.date(c.year + c.month // 12, c.month % 12 + 1, 1) - dt.timedelta(days=1)).day
    projected = used / max(day, 0.5) * days_in_month
    line = '%d of %d minutes used this month (on pace for ~%d)' % (used, limit, projected)
    if used >= 0.9 * limit:
        return 'bad', line + '. The Kalshi scans stop at %d.' % limit
    if used >= 0.75 * limit or projected > limit:
        return 'warn', line + '. Heading over the free limit.'
    return 'ok', line


def credits_row(credits, checked_at):
    if credits is None:
        return 'off', 'not read yet (comes from the next Kalshi main scan)'
    line = '%s Odds API credits left' % format(credits, ',')
    if credits < CREDITS_BAD:
        return 'bad', line + ': the scanner is about to stop pulling odds'
    if credits < CREDITS_WARN:
        return 'warn', line + ': running low'
    return 'ok', line


def freshness_rows(http, now):
    rows = []
    for name, repo, branch, max_h in FRESHNESS:
        if repo in PAUSED:
            rows.append((name, 'off', PAUSED[repo]))
            continue
        status, data = http.gh('/repos/%s/%s/branches/%s' % (OWNER, repo, branch))
        if status != 200:
            rows.append((name, 'off', "can't read it (the token needs Contents: Read on %s)" % repo if status in (403, 404) else "couldn't check"))
            continue
        when = stamp(data['commit']['commit']['committer']['date'])
        age = (now - when).total_seconds() / 3600
        rows.append((name, 'bad' if age > max_h else 'ok', 'updated %s' % ago(age)))
    return rows


def services_rows(http, state):
    """Outside services. A service counts as down only after failing two checks in a row (one blip is ignored)."""
    fails = state.setdefault('service_fails', {})
    down, slow = [], []
    for name, url, feeds in SERVICES:
        if 'Kalshi-Formula-6' in PAUSED and feeds.startswith('Kalshi'):
            continue
        t0 = time.time()
        status, _, _ = http(url, timeout=12)
        took = time.time() - t0
        if status is None or status >= 500:
            fails[name] = fails.get(name, 0) + 1
            if fails[name] >= 2:
                down.append('%s (%s)' % (name, feeds))
        else:
            fails[name] = 0
            if took > 8:
                slow.append(name)
    notices = []
    for name, url in STATUS_PAGES:
        status, body, _ = http(url, timeout=12)
        try:
            s = json.loads(body.decode()).get('status', {}) if status == 200 else {}
        except ValueError:
            s = {}
        if s.get('indicator') not in (None, 'none'):
            notices.append('%s: %s' % (name, s.get('description', 'having problems')))
    if down:
        return 'bad', 'down: ' + ', '.join(down) + ('' if not notices else ' · ' + '; '.join(notices))
    if notices or slow:
        return 'warn', '; '.join(notices + (['slow: ' + ', '.join(slow)] if slow else []))
    return 'ok', 'all %d services answering; GitHub and Discord normal' % len(SERVICES)


WHISK3Y_HEALTH = 'https://whisk3y-live-feed.sphelps693.workers.dev/health'   # the X feed Worker's read-only status
WHISK3Y_STALE_MIN = 30    # the Worker scans every minute and saves a snapshot about every 15 minutes
X_FEED_WARN_PCT, X_FEED_BAD_PCT = 50, 20   # the free source fails at random (about 1 check in 4 on 2026-12-22)
X_FEED_WAITING = ('feed_backoff',)   # a short pause after X rate-limits one account; the Worker retries it by itself


def x_feed_row(http, now):
    """🐦 X feed (the Whisk3y Worker): every account's last scan, and whether a fallback source is in use.
    A snapshot older than WHISK3Y_STALE_MIN means the Worker has stopped scanning (bad). One failed account is bad;
    a Nitter fallback is a warning, since the posts still come through."""
    status, body, _ = http(WHISK3Y_HEALTH, timeout=12)
    if status != 200:
        return 'warn', "couldn't read the feed's status page (%s)" % (status or 'no answer')
    try:
        page = json.loads(body.decode())
        snap = page.get('lastSnapshot') or {}
        checked = dt.datetime.fromisoformat(snap['checkedAt'].replace('Z', '+00:00'))
    except (ValueError, KeyError, AttributeError, TypeError):
        return 'warn', 'the feed status page has no readable snapshot'
    age = (now - checked).total_seconds() / 60
    if age > WHISK3Y_STALE_MIN:
        return 'bad', 'last scan was %d min ago: the feed has stopped scanning' % age
    # Since v2.6 one snapshot covers a single minute (a few accounts, or none due), so judge the whole last hour instead.
    hour = (page.get('intelligence') or {}).get('last1h') or {}
    if hour.get('polls') is not None:
        polls, good = hour['polls'], hour.get('ok') or 0
        if not polls:
            return 'bad', 'no account was checked in the last hour'
        pct, unsent = round(100 * good / polls), hour.get('sendFail') or 0
        line = '%d%% of %d account checks worked in the last hour, %d posts sent' % (pct, polls, hour.get('sent') or 0)
        if pct < X_FEED_BAD_PCT:
            return 'bad', line
        if unsent:
            return 'warn', line + ', %d could not be posted to Discord' % unsent
        return ('warn' if pct < X_FEED_WARN_PCT else 'ok'), line
    accounts = snap.get('accounts') or []
    if not accounts:
        return 'warn', 'the feed is running but watching 0 accounts (account list empty?)'
    broken, waiting, fallback = [], [], []
    for a in accounts:
        name, st, feed = a.get('account', '?'), a.get('status'), a.get('feed') or {}
        if st in X_FEED_WAITING:
            waiting.append('@%s' % name)
        elif st not in ('ok', 'initialized'):
            broken.append('@%s %s' % (name, st))
        elif feed.get('source') not in (None, 'fxtwitter'):
            fallback.append('@%s on %s' % (name, feed.get('source')))
    if broken:
        return 'bad', 'not scanning: ' + ', '.join(broken)
    if waiting and len(waiting) * 2 > len(accounts):
        return 'bad', 'most accounts rate-limited (%d of %d waiting): %s' % (len(waiting), len(accounts), ', '.join(waiting))
    if waiting or fallback:
        notes = (['%s briefly rate-limited, retrying' % ', '.join(waiting)] if waiting else []) + fallback
        return 'warn', 'running, but ' + '; '.join(notes)
    return 'ok', 'all %d accounts scanning' % len(snap.get('accounts') or [])


# ☁️ Cloudflare Workers, checked from outside Cloudflare (added 2026-12-17). The 5-minute watchdog
# (whisk3y-scanner-health) watches these from inside; this row watches them, and the watchdog itself, from GitHub.
CLOUD_WORKERS = [
    ('Pump scanner', 'https://whisk3y-pump-scanner.sphelps693.workers.dev/health'),
    ('Alpha monitor', 'https://whisk3y-alpha-monitor.sphelps693.workers.dev/health'),
    ('Ultimate meme', 'https://whisk3y-ultimate-meme.sphelps693.workers.dev/health'),
    ('Watchdog', 'https://whisk3y-scanner-health.sphelps693.workers.dev/health'),
]


def cloud_row(http, state):
    """A Worker counts as down only after two failed checks in a row. The watchdog must also say it scanned recently
    (monitorFresh): if it stopped, nothing inside Cloudflare is watching the scanners."""
    fails = state.setdefault('cloud_fails', {})
    down, stale = [], []
    for name, url in CLOUD_WORKERS:
        status, body, _ = http(url, timeout=12)
        try:
            data = json.loads(body.decode()) if status == 200 else None
        except ValueError:
            data = None
        if not isinstance(data, dict):
            fails[name] = fails.get(name, 0) + 1
            if fails[name] >= 2:
                down.append('%s (%s)' % (name, status or 'no answer'))
            continue
        fails[name] = 0
        if name == 'Watchdog' and data.get('monitorFresh') is False:
            stale.append('the 5-minute watchdog stopped scanning (last scan %s)' % (data.get('lastScan') or 'never'))
    if down or stale:
        return 'bad', '; '.join((['down: ' + ', '.join(down)] if down else []) + stale)
    return 'ok', 'all %d Workers answering; watchdog scanning' % len(CLOUD_WORKERS)


# 📭 Channels that should never go quiet this long (hours). Edited-in-place boards (dashboard, live scores) are left
# out: editing a message does not change a channel's latest message. A channel the bot can't find is skipped.
# Limits sit above the longest normal gap seen Dec 18-22 2026. Pump Calls is paused and Kalshi removed, so neither is watched.
QUIET_LIMITS = [('new-launches', 1), ('premium-preview', 7), ('x-feed', 8), ('graduates', 12),
                ('breaking-news', 30), ('narrative-alerts', 30),
                ('insider-buys', 96), ('congress-trades', 96), ('lottery-value', 96), ('free-games', 168)]
DISCORD_EPOCH_MS = 1420070400000


def snowflake_time(sid):
    return dt.datetime.fromtimestamp(((int(sid) >> 22) + DISCORD_EPOCH_MS) / 1000, dt.timezone.utc)


def discord_get(http, path, bot_token, tries=4, sleep=time.sleep):
    """One Discord read. When Discord is busy (429) it waits as long as Discord asks (10 s at most) and tries again."""
    for left in range(tries - 1, -1, -1):
        status, body, _ = http(DISCORD_API + path, auth='Bot ' + bot_token)
        if status != 429 or not left:
            return status, body
        try:
            wait = float(json.loads(body.decode())['retry_after'])
        except (ValueError, KeyError, TypeError, AttributeError):
            wait = 2.0
        sleep(min(max(wait, 0.5), 10) + 0.25)


def quiet_row(http, bot_token, now, sleep=time.sleep):
    """A scanner can run 'green' and still post nothing. This reads each channel's latest message time."""
    if not bot_token:
        return 'off', 'DISCORD_BOT_TOKEN not available'
    def api(path):
        status, body = discord_get(http, path, bot_token, sleep=sleep)
        if status != 200:
            raise RuntimeError('Discord %s' % status)
        return json.loads(body.decode())
    try:
        gid = api('/users/@me/guilds')[0]['id']
        chans = {norm_channel(c['name']): c for c in api('/guilds/%s/channels' % gid)}
    except (RuntimeError, ValueError, IndexError, KeyError) as e:
        return 'warn', "couldn't read the channels (%s)" % e
    quiet, watched = [], 0
    for name, limit in QUIET_LIMITS:
        c = chans.get(norm_channel(name))
        if not c:
            continue
        watched += 1
        last = c.get('last_message_id')
        try:
            age = (now - snowflake_time(last)).total_seconds() / 3600 if last else None
        except (TypeError, ValueError):
            age = None
        if age is None or age > limit:
            quiet.append('#%s %s' % (name, 'has no posts' if age is None else 'quiet for %s' % ago(age, False)))
    if quiet:
        return 'warn', 'longer than normal: ' + ', '.join(quiet)
    return 'ok', 'all %d watched channels posting normally' % watched


def permissions(perms_base, overwrites, everyone_id, role_ids, member_id):
    """Discord effective permissions in a channel for a member (Discord's documented order)."""
    if perms_base & P['ADMIN']:
        return (1 << 53) - 1
    p = perms_base
    by = {o['id']: o for o in overwrites or []}
    if everyone_id in by:
        p = (p & ~int(by[everyone_id]['deny'])) | int(by[everyone_id]['allow'])
    deny = allow = 0
    for rid in role_ids:
        if rid in by:
            deny |= int(by[rid]['deny']); allow |= int(by[rid]['allow'])
    p = (p & ~deny) | allow
    if member_id in by:
        p = (p & ~int(by[member_id]['deny'])) | int(by[member_id]['allow'])
    return p


KALSHI_CHANNELS = {'kalshi-picks', 'paper-trades', 'whale-buys'}


def discord_row(http, bot_token):
    if not bot_token:
        return 'off', 'DISCORD_BOT_TOKEN not available'
    def api(path):
        status, body, _ = http(DISCORD_API + path, auth='Bot ' + bot_token)
        if status != 200:
            raise RuntimeError('Discord %s on %s' % (status, path.split('/')[1]))
        return json.loads(body.decode())
    try:
        me = api('/users/@me')
        gid = api('/users/@me/guilds')[0]['id']
        roles = {r['id']: r for r in api('/guilds/%s/roles' % gid)}
        member = api('/guilds/%s/members/%s' % (gid, me['id']))
        chans = api('/guilds/%s/channels' % gid)
    except (RuntimeError, ValueError, IndexError, KeyError) as e:
        return 'bad', "bot can't read the server (%s)" % e
    base = int(roles[gid]['permissions'])
    for rid in member.get('roles', []):
        base |= int(roles.get(rid, {}).get('permissions', 0))
    problems = []
    missing = sorted(n for n in BOT_NEEDS if not (base & P[n]) and not (base & P['ADMIN']))
    if missing:
        problems.append('bot role is missing %s' % ', '.join(_perm_names(missing)))
    names = {norm_channel(c['name']): c for c in chans}
    expected = [n for n in EXPECTED_CHANNELS if not ('Kalshi-Formula-6' in PAUSED and n in KALSHI_CHANNELS)]
    gone = [n for n in expected if norm_channel(n) not in names]
    if gone:
        problems.append('missing channel%s: %s' % ('' if len(gone) == 1 else 's', ', '.join('#' + n for n in gone)))
    for cname, need in BOT_CHANNELS.items():
        c = names.get(norm_channel(cname))
        if not c:
            continue
        eff = permissions(base, c.get('permission_overwrites'), gid, member.get('roles', []), me['id'])
        lack = sorted(n for n in need if not eff & P[n])
        if lack and not (missing and set(lack) <= set(missing)):
            problems.append("bot can't %s in #%s" % (', '.join(_perm_names(lack)), c['name']))
    if problems:
        return 'bad', '; '.join(problems)
    return 'ok', 'bot permissions and all %d channels OK' % len(expected)


def _perm_names(keys):
    words = {'VIEW': 'see channels', 'SEND': 'send messages', 'EMBED': 'embed links', 'ATTACH': 'attach files',
             'HISTORY': 'read history', 'POLLS': 'create polls', 'THREADS': 'create threads',
             'SEND_THREADS': 'send messages in threads'}
    return [words.get(k, k) for k in keys]


# --- morning briefing ---------------------------------------------------------------------------------------------
def briefing(http, now, state, results, system):
    c = now.astimezone(CENTRAL)
    fields = []
    # Uptime: problems in the last 24 h
    day_ago = now - dt.timedelta(hours=24)
    inc = [i for i in state.get('incidents', []) if stamp(i['start']) >= day_ago or not i.get('end')]
    if inc:
        lines = ['• **%s** · %s%s' % (i['name'], i['line'], ' (fixed)' if i.get('end') else ' (still open)') for i in inc[-10:]]
    else:
        lines = ['No problems in the last 24 hours. Every scanner ran on time.']
    restarts = [r for r in state.get('restart_log', []) if stamp(r['at']) >= day_ago]
    if restarts:
        lines.append('🔁 Restarted automatically: ' + ', '.join(sorted({r['name'] for r in restarts})))
    fields.append({'name': '🩺 Last 24 hours', 'value': '\n'.join(lines)[:1024]})
    # Kalshi results (needs Contents: Read on the private repo)
    k = kalshi_summary(http)
    if k:
        fields.append({'name': '📈 Kalshi paper trading', 'value': k[:1024]})
    m = meme_summary(http)
    if m:
        fields.append({'name': '🐸 Meme radar (paper)', 'value': m[:1024]})
    # Keep-an-eye numbers
    sysline = ['%s %s' % (name, line) for name, st, line in system if name in ('🎯 Odds API', '⏳ GitHub minutes', '🔑 Token')]
    if sysline:
        fields.append({'name': '📊 Numbers', 'value': '\n'.join(sysline)[:1024]})
    # Waiting on you
    prs = open_prs(http)
    bad = [r for r in results + system if r[1] in ('bad', 'warn')]
    todo = ['• Merge or close: %s' % p for p in prs[:8]] + ['• Fix: **%s** · %s' % (n, l) for n, _, l in bad[:6]]
    fields.append({'name': '📝 Waiting on you', 'value': ('\n'.join(todo) if todo else 'Nothing. Enjoy your day.')[:1024]})
    return {'username': USERNAME, 'embeds': [{'title': '☀️ Good morning: %s' % c.strftime('%A, %B %-d'),
                                              'color': 16766720, 'fields': fields,
                                              'footer': {'text': 'Daily briefing · 8 AM Central'}}]}


def kalshi_summary(http):
    if 'Kalshi-Formula-6' in PAUSED:
        return 'Kalshi is ' + PAUSED['Kalshi-Formula-6'] + '.'
    s1, paper = http.gh('/repos/%s/Kalshi-Formula-6/contents/paper_summary.json?ref=research-data' % OWNER, raw=True)
    s2, shadow = http.gh('/repos/%s/Kalshi-Formula-6/contents/shadow_summary.json?ref=research-data' % OWNER, raw=True)
    if s1 != 200 or s2 != 200:
        return 'Add **Contents: Read** for Kalshi-Formula-6 to the starter token to see results here.'
    try:
        paper, shadow = json.loads(paper.decode()), json.loads(shadow.decode())
    except ValueError:
        return None
    lines = []
    o = paper.get('overall') or {}
    if o.get('trades'):
        lines.append('**Live picks:** %s' % record(o))
    ranked = []
    for name, t in (shadow.get('tests') or {}).items():
        r, cl = t.get('record') or {}, t.get('closing_price') or {}
        if not r.get('trades'):
            lines.append('🧪 **%s:** no trades yet' % name)
            continue
        need = WEATHER_READY if t.get('kind') == 'weather' else GAME_READY
        ready = (r.get('settled') or 0) >= need[0] and (cl.get('n') or 0) >= need[1]
        clv = ' · closing %+.1f¢' % (100 * cl['avg']) if cl.get('avg') is not None else ''
        ranked.append(((cl.get('avg') or -9), '🧪 **%s:** %s%s · %d/%d to review%s' % (
            name, record(r), clv, min(r.get('settled') or 0, need[0]), need[0], ' ✅ **ready for review**' if ready else '')))
    lines += [x for _, x in sorted(ranked, reverse=True)]
    return '\n'.join(lines) or None


def record(r):
    roi = ' (%+.0f%%)' % (100 * r['roi']) if r.get('roi') is not None else ''
    return '%d–%d, %s%s' % (r.get('won', 0), r.get('lost', 0), money(r.get('pnl') or 0), roi)


def money(x):
    return ('+$%.2f' if x >= 0 else '−$%.2f') % abs(x)


def meme_summary(http):
    status, body, _ = http('https://raw.githubusercontent.com/%s/meme-radar/radar-data/summary.json' % OWNER, timeout=15)
    if status != 200:
        return None
    try:
        d = json.loads(body.decode())
    except ValueError:
        return None
    rows = [('scoreboard', '🟢 Alerts'), ('graduate_scoreboard', '🎓 Graduates'), ('practice_scoreboard', '🧪 Near-misses'),
            ('graduate_practice_scoreboard', '🧪 Overnight graduates')]
    out = []
    for key, name in rows:
        b = d.get(key) or {}
        if b.get('closed'):
            out.append('**%s:** %d–%d, avg %+.1f%% per trade, %s' % (name, b.get('wins', 0), b.get('losses', 0),
                                                                    100 * (b.get('avg_return') or 0), money(b.get('pnl') or 0)))
    return '\n'.join(out) or None


def open_prs(http):
    out = []
    for repo in REPOS:
        status, data = http.gh('/repos/%s/%s/pulls?state=open&per_page=10' % (OWNER, repo))
        if status == 200:
            out += ['[%s #%d](%s) %s' % (repo, p['number'], p['html_url'], p['title'][:60]) for p in data]
    return out


# --- board and alerts ---------------------------------------------------------------------------------------------
ICON = {'ok': '🟢', 'warn': '🟡', 'bad': '🔴', 'off': '⚪'}


def board(results, system, now, restarted):
    bad = [r for r in results + system if r[1] == 'bad']
    warn = [r for r in results + system if r[1] == 'warn']
    head = ('🟢 **All systems running**' if not bad and not warn else
            '🔴 **%d problem%s**' % (len(bad), '' if len(bad) == 1 else 's') if bad else
            '🟡 **%d warning%s**' % (len(warn), '' if len(warn) == 1 else 's'))
    def lines(rows):
        return '\n'.join('%s **%s** · %s%s' % (ICON[st], name, line, ' 🔁 restarted' if name in restarted else '')
                         for name, st, line in rows)
    c = now.astimezone(CENTRAL)
    return {'username': USERNAME, 'embeds': [{
        'title': '🩺 System status', 'description': (head + '\n\n**Scanners**\n' + lines(results))[:4000],
        'fields': [{'name': '⚙️ System', 'value': lines(system)[:1024]}] if system else [],
        'color': 15158332 if bad else 16312092 if warn else 3066993,
        'footer': {'text': 'Checked %s · ⚪ = not scheduled now · If this time is 2+ hours old, the checker stopped.'
                           % c.strftime('%a %b %-d, %-I:%M %p Central')}}]}


def changes(rows, prev):
    """New problems/warnings and recoveries since the last check."""
    now_bad = {n: l for n, st, l in rows if st in ('bad', 'warn')}
    new = [(n, l) for n, l in now_bad.items() if n not in prev]
    fixed = [n for n in prev if n not in now_bad and any(n == r[0] for r in rows)]
    return new, fixed


def webhook(http, url, method, body, msg_id=None):
    target = url.split('?')[0] + ('/messages/%s' % msg_id if msg_id else '') + ('?wait=true' if method == 'POST' else '')
    status, data, _ = http(target, method, body)
    try:
        return status, json.loads(data.decode()) if data else {}
    except ValueError:
        return status, {}


def restart(http, check):
    status, _ = http.gh('/repos/%s/%s/actions/workflows/%s/dispatches' % (OWNER, check[1], check[2]), 'POST', {'ref': 'main'})
    return status == 204, status


# --- main ---------------------------------------------------------------------------------------------------------
def main(now=None, env=os.environ, http=None, state_path=STATE):
    now = now or dt.datetime.now(dt.timezone.utc)
    http = http or Http(env.get('STARTER_TOKEN', ''))
    hook = env.get('STATUS_WEBHOOK_URL', '')
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}

    # Scanners
    results, restarted = [], []
    logs_seen = state.setdefault('logs_seen', {})
    auto = env.get('STATUS_AUTO_RESTART', 'on').lower() != 'off'
    restarts = state.setdefault('restarts', {})
    for check in CHECKS:
        name = check[0]
        if check[1] in PAUSED:
            results.append((name, 'off', PAUSED[check[1]]))
            continue
        runs = runs_for(http, check[1], check[2])
        st, line, kind = judge(check, runs, now)
        # Delivery check: newest finished run's log, read once per run.
        done = [r for r in runs or [] if r['status'] == 'completed' and r.get('conclusion') == 'success']
        if done:
            rid = str(done[0]['id'])
            seen = logs_seen.get(name) or {}
            if seen.get('run') != rid:
                log = run_log(http, check[1], rid)
                if log is not None:
                    seen = {'run': rid, 'issues': delivery_issues(log)}
                    if check[2] == 'unified-research.yml':
                        record_boards(state, log, stamp(done[0]['updated_at']))
                        cr = odds_credits(log)
                        if cr is not None:
                            state['credits'] = {'remaining': cr, 'at': now.isoformat()}
                    logs_seen[name] = seen
            if seen.get('issues') and st == 'ok':
                st, line = 'warn', '%s, but %s' % (line, '; '.join(seen['issues']))
        # Auto-restart: once per problem, for a missed or failed run.
        if st == 'bad' and kind in ('missed', 'failed') and check[7] and auto and hook:
            last = restarts.get(name)
            if not last or (now - stamp(last)).total_seconds() > 3 * 3600:
                ok, code = restart(http, check)
                if ok:
                    restarts[name] = now.isoformat(); restarted.append(name)
                    state.setdefault('restart_log', []).append({'name': name, 'at': now.isoformat(), 'why': line})
                else:
                    line += " (couldn't restart it: %s)" % ('the starter token needs access to %s' % check[1]
                                                            if code in (403, 404) else 'GitHub said %s' % code)
        elif st == 'ok':
            restarts.pop(name, None)
        results.append((name, st, line))

    # System
    system = []
    system.append(('🔑 Token',) + token_row(http, now))
    limit = int(env.get('STATUS_MINUTES_LIMIT') or 2000)
    system.append(('⏳ GitHub minutes',) + minutes_paused(minutes_row(http, now, state, limit)))
    cr = state.get('credits') or {}
    if 'Kalshi-Formula-6' in PAUSED:
        system.append(('🎯 Odds API', 'off', 'Kalshi ' + PAUSED['Kalshi-Formula-6']))
        system.append(('🏆 Kalshi boards', 'off', 'Kalshi ' + PAUSED['Kalshi-Formula-6']))
    else:
        system.append(('🎯 Odds API',) + credits_row(cr.get('remaining'), cr.get('at')))
        system.append(('🏆 Kalshi boards',) + boards_row(state, now))
    for name, st, line in freshness_rows(http, now):
        system.append(('🗂️ ' + name, st, line))
    system.append(('🌐 Outside services',) + services_rows(http, state))
    system.append(('🐦 X feed',) + x_feed_row(http, now))
    system.append(('☁️ Cloudflare Workers',) + cloud_row(http, state))
    system.append(('🤖 Discord server',) + discord_row(http, env.get('DISCORD_BOT_TOKEN', '')))
    system.append(('📭 Channel activity',) + quiet_row(http, env.get('DISCORD_BOT_TOKEN', ''), now))

    for name, st, line in results + system:
        print('%-4s %s: %s%s' % (st.upper(), name, line, ' [restarted]' if name in restarted else ''))
    if not hook:
        print('STATUS_WEBHOOK_URL secret is missing: nothing posted.')
        return 0

    # Board, alerts, incidents
    msg = board(results, system, now, restarted)
    status = None
    if state.get('board_id'):
        status, _ = webhook(http, hook, 'PATCH', msg, state['board_id'])
    if status not in (200, 204):
        status, data = webhook(http, hook, 'POST', msg)
        if data.get('id'):
            state['board_id'] = data['id']
    rows = results + system
    prev = state.get('bad', {})
    new, fixed = changes(rows, prev)
    ping = env.get('STATUS_PING_USER_ID', '').strip()
    if new:
        text = ('<@%s> ' % ping if ping else '') + '⚠️ **Something needs a look:**\n' + '\n'.join(
            '• **%s** · %s%s' % (n, l, ' (🔁 restarted it)' if n in restarted else '') for n, l in new)
        webhook(http, hook, 'POST', {'username': USERNAME, 'content': text[:1900], 'allowed_mentions': {'users': [ping] if ping else []}})
    if fixed:
        webhook(http, hook, 'POST', {'username': USERNAME, 'content': '✅ **Back to normal:** ' + ', '.join(fixed),
                                     'allowed_mentions': {'parse': []}})
    incidents = state.setdefault('incidents', [])
    for n, l in new:
        incidents.append({'name': n, 'line': l, 'start': now.isoformat()})
    for n in fixed:
        for i in incidents:
            if i['name'] == n and not i.get('end'):
                i['end'] = now.isoformat()
    week_ago = now - dt.timedelta(days=7)
    state['incidents'] = [i for i in incidents if stamp(i['start']) >= week_ago or not i.get('end')][-100:]
    state['restart_log'] = [r for r in state.get('restart_log', []) if stamp(r['at']) >= week_ago][-100:]
    state['bad'] = {n: l for n, st, l in rows if st in ('bad', 'warn')}

    # Morning briefing, once a day at 8 AM Central (or the first check after it)
    c = now.astimezone(CENTRAL)
    today = c.date().isoformat()
    if 8 <= c.hour < 12 and state.get('briefed') != today:
        s, _ = webhook(http, hook, 'POST', briefing(http, now, state, results, system))
        if s in (200, 204):
            state['briefed'] = today

    state['checked_at'] = now.isoformat()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state))
    return 0


if __name__ == '__main__':
    sys.exit(main())
