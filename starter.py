"""Odds & Ends starter: one cron-job.org job starts every scanner on time.

GitHub drops many scheduled runs, but runs started through the API (workflow_dispatch) always start. cron-job.org calls
this workflow at :07, :22, :37 and :52 every hour (Central time); each call starts the scanners that are due in that
15-minute slot. The scanners keep their own GitHub schedules as backups; they are guarded, so an extra start is harmless.

Needs the repo secret STARTER_TOKEN: a fine-grained GitHub token with Actions read & write on every repo in JOBS.
MODE=check only confirms the token can reach each workflow (starts nothing). The token is never printed.
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

OWNER = 'WhiskeyGinger'
CENTRAL = ZoneInfo('America/Chicago')
WEEKDAYS = range(0, 5)
EVERY_DAY = range(0, 7)

# (title, repo, workflow file, days, hours (Central), minute window). A call lands in one window per 15 minutes.
#   :07 slot = minutes 0-14, :22 = 15-29, :37 = 30-44, :52 = 45-59 (pre-game: 47-59 only).
JOBS = [
    ('Crunch time', 'prediction-contest', 'crunch.yml', EVERY_DAY, range(10, 23), range(0, 15)),
    ('Meme radar', 'meme-radar', 'radar.yml', EVERY_DAY, range(0, 24), range(0, 15)),
    ("Pick'em polls", 'prediction-contest', 'contest.yml', EVERY_DAY, range(10, 23), range(0, 60)),
    ('Insider buys', 'insider-buys', 'insider-buys.yml', WEEKDAYS, range(6, 18), range(15, 30)),
    ('Congress trades', 'congress-trades', 'congress-trades.yml', WEEKDAYS, range(7, 18, 2), range(30, 45)),
    ('Health check', 'prediction-contest', 'health.yml', EVERY_DAY, range(0, 24), range(15, 30)),
    # :52 keeps the pre-game check away from the main Kalshi scan (~:37-:46), which shares its Discord cache.
    # Kalshi pre-game check: removed 2026-12-20 while Kalshi is on hold (owner). To restore:
    # ('Kalshi pre-game check', 'Kalshi-Formula-6', 'pregame.yml', EVERY_DAY, range(10, 22), range(47, 60)),
    # Your private assistant: every slot, around the clock. Each run stays on ~13.5 min; a start that lands while one is
    # still finishing just waits its turn (concurrency group), so there is no gap.
    ('Personal assistant', 'prediction-contest', 'assistant.yml', EVERY_DAY, range(0, 24), range(0, 60)),
    # 🥃 Whisk3y bot (added 2026-12-07): the owner's server assistant, same rhythm as the personal assistant.
    ('Whisk3y bot', 'prediction-contest', 'whisk3y-bot.yml', EVERY_DAY, range(0, 24), range(0, 60)),
    # 📒 Track record page (added 2026-12-07): rebuilt hourly in the :37 slot; published only when RECORD_PUBLISH=on.
    ('Track record', 'prediction-contest', 'record.yml', EVERY_DAY, range(0, 24), range(30, 45)),
    # 🏈 Fantasy football (added 2026-12-06): every slot 7 AM-10 PM so inactive alerts land within ~15 min of the news;
    # each run exits in seconds unless the Tuesday board or a kickoff window is due.
    ('Fantasy football', 'prediction-contest', 'fantasy.yml', EVERY_DAY, range(7, 23), range(0, 60)),
    # 🗿 Cult coins (added 2026-12-07): its daily 9:47 AM GitHub schedule kept arriving ~7 hours late (4:29 PM on
    # Dec 4, 5 and 6), so the starter now starts it at 9:52 AM, with an 11:52 AM backup. cult.py runs once per
    # Central day ("Already ran today"), so the backup and the old GitHub schedule do nothing once it has run.
    ('Cult coins', 'meme-radar', 'cult.yml', EVERY_DAY, (9, 11), range(45, 60)),
    # 🎮 Free games (added 2026-12-16): its every-2-hours GitHub schedule mostly never arrives, so it only ran when the
    # health check restarted it (~every 4 h, a red BAD line each time). The starter now starts it every 2 hours in the
    # :22 slot; its concurrency group and posted-games memory make an extra start harmless.
    ('Free games', 'free-game-alerts', 'free-games.yml', EVERY_DAY, range(0, 24, 2), range(15, 30)),
    # 🏈 NFL pick'em sheet (added 2026-12-20, moved from the paused Kalshi repo): hourly in the :37 slot.
    ("NFL pick'em", 'prediction-contest', 'nfl-pickem.yml', EVERY_DAY, range(0, 24), range(30, 45)),
    # 🔐 Weekly restore check + permission audit (added 2026-12-17): Mondays in the 7:52 AM slot.
    ('Permission audit', 'prediction-contest', 'restore-check.yml', (0,), (7,), range(45, 60)),
]
# Watchers that stay on for hours: while one is running or waiting, starting another only queues a run that GitHub
# cancels later (it clutters the run list and can look "stuck in the queue" to the health check), so it is skipped.
SKIP_IF_ACTIVE = {'crunch.yml'}


def due(now):
    """Jobs due at `now` (any timezone; judged in Central time)."""
    c = now.astimezone(CENTRAL)
    return [j for j in JOBS if c.weekday() in j[3] and c.hour in j[4] and c.minute in j[5]]


def call(token, method, repo, file, body=None):
    url = 'https://api.github.com/repos/%s/%s/actions/workflows/%s%s' % (OWNER, repo, file, '/dispatches' if method == 'POST' else '')
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'OddsAndEnds-starter'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return None


def active(token, repo, file):
    """True when the workflow has a run queued, waiting or in progress; None when GitHub can't be read."""
    url = 'https://api.github.com/repos/%s/%s/actions/workflows/%s/runs?per_page=10' % (OWNER, repo, file)
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                               'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'OddsAndEnds-starter'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            runs = json.loads(r.read().decode()).get('workflow_runs', [])
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return any(r.get('status') != 'completed' for r in runs)


def main(now=None, token=None, mode=None, call=call, active=active):
    token = token if token is not None else os.environ.get('STARTER_TOKEN', '')
    mode = (mode or os.environ.get('MODE') or 'run').lower()
    if not token:
        print('STARTER_TOKEN secret is missing. Add it under Settings > Secrets and variables > Actions.')
        return 1
    if mode == 'check':
        jobs, method, ok = JOBS, 'GET', (200,)
    else:
        jobs, method, ok = due(now or dt.datetime.now(dt.timezone.utc)), 'POST', (204,)
    if not jobs:
        print('Nothing due in this slot.')
        return 0
    bad = 0
    for title, repo, file, *_ in jobs:
        if method == 'POST' and file in SKIP_IF_ACTIVE and active(token, repo, file):
            print('⏭️ %s: already running or waiting to start, not started again' % title)
            continue
        status = call(token, method, repo, file, {'ref': 'main'} if method == 'POST' else None)
        good = status in ok
        bad += not good
        hint = '' if good else {401: ' (token is wrong or expired)', 403: ' (token lacks Actions: Read and write)',
                                404: ' (token does not include this repo)'}.get(status, '')
        print('%s %s: %s %s%s' % ('✅' if good else '❌', title, 'reachable' if mode == 'check' else 'started', status, hint))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
