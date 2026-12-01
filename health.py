"""🩺 Odds & Ends health check: is every scanner running like it's supposed to?

Started every hour by the starter (starter.py). Reads each scanner's GitHub Actions runs and posts to a private
#system-status channel through a webhook:
  * one status board, edited in place every hour (green / red per scanner, last run, what's wrong);
  * a separate ⚠️ alert when something breaks (pings the owner) and a ✅ message when it recovers. Nothing repeats.
Read-only: it never starts, stops or changes a scanner.

Secrets: STARTER_TOKEN (already used by the starter; Actions read on the private Kalshi repo, public repos read anyway)
and STATUS_WEBHOOK_URL (the #system-status channel's webhook). Optional variable STATUS_PING_USER_ID: your Discord
user id, pinged on new problems. State lives in .state/health.json (Actions cache).
"""
import datetime as dt
import json
import os
import sys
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

# (name, repo, workflow file, days, active hours Central [start, end), max hours without a run, long_runner)
# A check only counts while its scanner is supposed to be running: from start+max_gap to end+max_gap.
# long_runner: a run still in progress counts as healthy (watchers that stay on for hours).
CHECKS = [
    ('⏱️ Starter (cron-job.org)', 'prediction-contest', 'starter.yml', ALL, (0, 24), 0.75, False),
    ('📈 Kalshi main scan', 'Kalshi-Formula-6', 'unified-research.yml', ALL, (0, 24), 3.75, False),
    ('⏰ Kalshi pre-game check', 'Kalshi-Formula-6', 'pregame.yml', ALL, (10, 22), 1.75, False),
    ('🐸 Meme radar', 'meme-radar', 'radar.yml', ALL, (0, 24), 1.5, True),
    ('🔥 Crunch time', 'prediction-contest', 'crunch.yml', ALL, (10, 23), 1.75, True),
    ("🏆 Pick'em polls", 'prediction-contest', 'contest.yml', ALL, (10, 23), 0.75, False),
    ('🏛️ Insider buys', 'insider-buys', 'insider-buys.yml', WEEKDAYS, (6, 18), 1.75, False),
    ('🏛️ Congress trades', 'congress-trades', 'congress-trades.yml', WEEKDAYS, (7, 18), 2.75, False),
    ('🎮 Free games', 'free-game-alerts', 'free-games.yml', ALL, (0, 24), 3.5, False),
    ('🎰 Lottery value', 'lottery-value', 'lottery.yml', ALL, (0, 24), 26, False),
    ('🏈 Team tracker', 'team-tracker', 'tracker.yml', ALL, (0, 24), 12, True),
]


def stamp(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00'))


def active(check, now):
    """Is this scanner supposed to have run within its max gap right now?"""
    _, _, _, days, (start, end), gap, _ = check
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
    """(ok, line) for one scanner from its newest runs (GitHub order: newest first). ok=None means 'not expected now'."""
    name, repo, file, days, hours, gap, long_runner = check
    if runs is None:
        return False, "couldn't read its runs from GitHub"
    if not runs:
        return (False if active(check, now) else None), 'no runs yet'
    latest = runs[0]
    age = (now - stamp(latest['created_at'])).total_seconds() / 3600
    when = ago(age)
    if latest['status'] != 'completed':
        if long_runner or age < 0.5:
            return True, 'running now (started %s)' % when
        if age > 1:
            return False, 'stuck: started %s and still not finished' % when
        return True, 'running now (started %s)' % when
    if latest.get('conclusion') == 'failure':
        return False, 'last run FAILED (%s)' % when
    done = [r for r in runs if r['status'] == 'completed' and r.get('conclusion') in ('success', 'skipped', 'neutral')]
    last_ok = stamp(done[0]['updated_at']) if done else None
    ok_age = (now - last_ok).total_seconds() / 3600 if last_ok else None
    if long_runner and ok_age is not None:
        age = min(age, ok_age)                        # a watcher counts until it ended, not from when it started
    if active(check, now) and age > gap:
        return False, 'no run for %s (expected every %s)' % (ago(age, suffix=False), ago(gap, suffix=False))
    return (True if active(check, now) else None), 'last run %s' % when


def ago(hours, suffix=True):
    m = int(round(hours * 60))
    text = '%d min' % m if m < 90 else '%.1f h' % (m / 60) if m < 48 * 60 else '%d days' % (m // 1440)
    return text + (' ago' if suffix else '')


def gh_runs(token, repo, file, opener=urllib.request.urlopen):
    url = 'https://api.github.com/repos/%s/%s/actions/workflows/%s/runs?per_page=6' % (OWNER, repo, file)
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': UA, 'X-GitHub-Api-Version': '2022-11-28'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        with opener(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return json.loads(r.read().decode()).get('workflow_runs', [])
    except (urllib.error.URLError, OSError, ValueError):
        return None


def board(results, now):
    bad = [r for r in results if r[1] is False]
    head = '🟢 **All systems running**' if not bad else '🔴 **%d problem%s**' % (len(bad), '' if len(bad) == 1 else 's')
    lines = []
    for name, ok, line in results:
        icon = '🟢' if ok else '🔴' if ok is False else '⚪'
        lines.append('%s **%s** · %s' % (icon, name, line + ('' if ok is not None else ' (off-hours)')))
    c = now.astimezone(CENTRAL)
    stamp_txt = c.strftime('%a %b %-d, %-I:%M %p Central')
    desc = head + '\n\n' + '\n'.join(lines) + '\n\n⚪ = not scheduled right now · checked hourly'
    return {'username': 'Odds & Ends | System Status', 'embeds': [{
        'title': '🩺 System status', 'description': desc[:4000], 'color': 3066993 if not bad else 15158332,
        'footer': {'text': 'Last checked ' + stamp_txt + ' · If this time is more than 2 hours old, the checker itself stopped.'}}]}


def changes(results, prev):
    """New problems and recoveries since the last check: ([(name, line)], [name])."""
    now_bad = {n: l for n, ok, l in results if ok is False}
    new = [(n, l) for n, l in now_bad.items() if n not in prev]
    fixed = [n for n in prev if n not in now_bad and any(n == r[0] for r in results)]
    return new, fixed


def webhook(url, method, body, msg_id=None, opener=urllib.request.urlopen):
    target = url.split('?')[0] + ('/messages/%s' % msg_id if msg_id else '') + ('?wait=true' if method == 'POST' else '')
    req = urllib.request.Request(target, data=json.dumps(body).encode(), method=method,
                                 headers={'Content-Type': 'application/json', 'User-Agent': UA})
    try:
        with opener(req, timeout=20) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, OSError, ValueError):
        return None, {}


def main(now=None, env=os.environ, get=gh_runs, post=webhook, state_path=STATE):
    now = now or dt.datetime.now(dt.timezone.utc)
    token, hook = env.get('STARTER_TOKEN', ''), env.get('STATUS_WEBHOOK_URL', '')
    results = [(c[0],) + judge(c, get(token, c[1], c[2]), now) for c in CHECKS]
    for name, ok, line in results:
        print('%s %s: %s' % ({True: 'OK ', False: 'BAD', None: 'off'}[ok], name, line))
    if not hook:
        print('STATUS_WEBHOOK_URL secret is missing: nothing posted.')
        return 0
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    prev = state.get('bad', {})
    msg = board(results, now)
    status = None
    if state.get('board_id'):
        status, _ = post(hook, 'PATCH', msg, state['board_id'])
    if status not in (200, 204):                       # first run, or the board was deleted: post a new one
        status, data = post(hook, 'POST', msg)
        if data.get('id'):
            state['board_id'] = data['id']
    new, fixed = changes(results, prev)
    ping = env.get('STATUS_PING_USER_ID', '').strip()
    if new:
        text = ('<@%s> ' % ping if ping else '') + '⚠️ **Something needs a look:**\n' + '\n'.join('• **%s** · %s' % x for x in new)
        post(hook, 'POST', {'username': 'Odds & Ends | System Status', 'content': text[:1900],
                            'allowed_mentions': {'users': [ping] if ping else []}})
    if fixed:
        post(hook, 'POST', {'username': 'Odds & Ends | System Status',
                            'content': '✅ **Back to normal:** ' + ', '.join(fixed), 'allowed_mentions': {'parse': []}})
    state['bad'] = {n: l for n, ok, l in results if ok is False}
    state['checked_at'] = now.isoformat()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state))
    return 0


if __name__ == '__main__':
    sys.exit(main())
