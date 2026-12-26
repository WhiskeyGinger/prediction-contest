"""📅 Barkeep's scheduled posts (owner, 2026-12-23). The owner approves the exact text once (draft → yes); Barkeep then posts that text
every day, week or month at the chosen Central time. Kept in the community state file in #mod-log, so restarts lose nothing.
A post is marked as done BEFORE it is sent: a crash can skip one, never send it twice. More than 3 hours late = skipped until next time."""
import datetime as dt
import re
from zoneinfo import ZoneInfo

CT = ZoneInfo('America/Chicago')
DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
FULL = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
LATE = dt.timedelta(hours=3)
MAX = 20


def parse(every, day, time):
    """('weekly', 'Monday', '9:00') -> 'weekly mon 09:00'; anything unclear → None."""
    m = re.match(r'^(\d{1,2}):(\d{2})$', str(time or '').strip())
    if every not in ('daily', 'weekly', 'monthly') or not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    at = '%02d:%s' % (int(m.group(1)), m.group(2))
    d = str(day or '').strip().lower()
    if every == 'daily':
        return 'daily - ' + at
    if every == 'weekly':
        return 'weekly %s %s' % (d[:3], at) if d[:3] in DAYS else None
    return 'monthly %d %s' % (int(d), at) if d.isdigit() and 1 <= int(d) <= 28 else None


def label(when):
    every, day, at = when.split()
    t = dt.datetime.strptime(at, '%H:%M').strftime('%I:%M %p').lstrip('0')
    return {'daily': 'every day', 'weekly': 'every ' + (FULL[DAYS.index(day)] if day in DAYS else ''),
            'monthly': 'on day %s of every month' % day}[every] + ' at %s Central' % t


def slot(when, now):
    """The latest planned moment at or before now."""
    every, day, at = when.split()
    h, m = map(int, at.split(':'))
    for back in range(0, 40):
        d = (now - dt.timedelta(days=back)).date()
        s = dt.datetime(d.year, d.month, d.day, h, m, tzinfo=CT)
        if s <= now and (every == 'daily' or every == 'weekly' and DAYS[d.weekday()] == day or every == 'monthly' and d.day == int(day)):
            return s
    return None


def add(state, cid, text, when, now):
    posts = state.setdefault('posts', [])
    if len(posts) >= MAX:
        return None
    n = max([p['id'] for p in posts] + [state.get('posts_no') or 0]) + 1
    state['posts_no'] = n
    posts.append({'id': n, 'ch': cid, 'text': text, 'when': when, 'last': now.isoformat()})
    return n


def tick(state, now, send, save, log=print):
    """Send what is due. send(channel id, text) posts; save() stores the state."""
    for p in state.get('posts') or []:
        s = slot(p['when'], now)
        if not s or s <= dt.datetime.fromisoformat(p['last']):
            continue
        p['last'] = now.isoformat()
        save()
        if now - s > LATE:
            log('scheduled post #%d skipped: too late' % p['id'])
            continue
        try:
            send(p['ch'], p['text'])
            log('scheduled post #%d sent' % p['id'])
        except RuntimeError as e:
            log('scheduled post #%d failed: %s' % (p['id'], str(e)[:80]))
