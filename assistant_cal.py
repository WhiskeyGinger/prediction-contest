"""Read a Google Calendar "secret address in iCal format" (no sign-in, no keys) and list events in a time window.

Handles timed and all-day events, time zones, cancelled events, moved/edited single occurrences (RECURRENCE-ID), EXDATE
and the common repeat rules (daily / weekly with days / monthly by date or "2nd Tuesday" / yearly, INTERVAL, COUNT, UNTIL).
"""
import datetime as dt
import re
from zoneinfo import ZoneInfo

UTC = dt.timezone.utc
DAYS = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU']


def unfold(text):
    return re.sub(r'\r?\n[ \t]', '', text).splitlines()


def parse_value(line):
    """'DTSTART;TZID=America/Chicago:20261206T090000' -> ('DTSTART', {'TZID': ...}, '2026...')"""
    head, _, value = line.partition(':')
    parts = head.split(';')
    params = dict(p.split('=', 1) for p in parts[1:] if '=' in p)
    return parts[0].upper(), params, value


def to_dt(value, params, tz):
    """(datetime aware, all_day)."""
    value = value.strip()
    if params.get('VALUE') == 'DATE' or re.fullmatch(r'\d{8}', value):
        d = dt.datetime.strptime(value[:8], '%Y%m%d')
        return d.replace(tzinfo=tz), True
    if value.endswith('Z'):
        return dt.datetime.strptime(value[:15], '%Y%m%dT%H%M%S').replace(tzinfo=UTC), False
    zone = tz
    if params.get('TZID'):
        try: zone = ZoneInfo(params['TZID'].strip('"'))
        except Exception: zone = tz
    return dt.datetime.strptime(value[:15], '%Y%m%dT%H%M%S').replace(tzinfo=zone), False


def unescape(s):
    return s.replace('\\n', ' ').replace('\\,', ',').replace('\\;', ';').replace('\\\\', '\\').strip()


def parse(text, tz):
    events = []
    cur = None
    for line in unfold(text):
        if line == 'BEGIN:VEVENT': cur = {'exdates': set()}; continue
        if line == 'END:VEVENT':
            if cur and cur.get('start'): events.append(cur)
            cur = None; continue
        if cur is None or ':' not in line: continue
        name, params, value = parse_value(line)
        if name == 'SUMMARY': cur['title'] = unescape(value)
        elif name == 'LOCATION': cur['location'] = unescape(value)
        elif name == 'UID': cur['uid'] = value
        elif name == 'STATUS': cur['status'] = value.upper()
        elif name == 'RRULE': cur['rrule'] = dict(p.split('=', 1) for p in value.split(';') if '=' in p)
        elif name == 'DTSTART': cur['start'], cur['all_day'] = to_dt(value, params, tz)
        elif name == 'DTEND': cur['end'] = to_dt(value, params, tz)[0]
        elif name == 'RECURRENCE-ID': cur['recurrence_id'] = to_dt(value, params, tz)[0]
        elif name == 'EXDATE':
            for v in value.split(','):
                try: cur['exdates'].add(to_dt(v, params, tz)[0].astimezone(UTC))
                except ValueError: pass
    return events


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return d.year + y, m + 1


def nth_weekday(year, month, wd, n):
    """n-th (1..5, or -1 for last) weekday `wd` (0=Mon) of a month, or None."""
    first = dt.date(year, month, 1)
    if n > 0:
        d = first + dt.timedelta(days=(wd - first.weekday()) % 7 + 7 * (n - 1))
        return d if d.month == month else None
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - dt.timedelta(days=1)
    return last - dt.timedelta(days=(last.weekday() - wd) % 7)


def occurrences(ev, start, end, limit=1500):
    """Start times of `ev` that fall in [start, end)."""
    s0 = ev['start']; rule = ev.get('rrule')
    if not rule:
        return [s0] if start - (ev.get('end', s0) - s0) <= s0 < end else []
    freq = rule.get('FREQ', 'DAILY'); step = int(rule.get('INTERVAL', '1') or 1)
    count = int(rule['COUNT']) if rule.get('COUNT') else None
    until = None
    if rule.get('UNTIL'):
        try: until = to_dt(rule['UNTIL'], {}, s0.tzinfo)[0]
        except ValueError: until = None
    byday = [d for d in (rule.get('BYDAY') or '').split(',') if d]
    tz = s0.tzinfo
    out, n = [], 0

    def emit(c):
        nonlocal n
        if c < s0: return True
        if until and c > until: return False
        n += 1
        if count and n > count: return False
        if start <= c < end and c.astimezone(UTC) not in ev['exdates']: out.append(c)
        return c < end

    def at(d):  # same wall-clock time on date d, in the event's zone (keeps 9 AM across DST)
        return dt.datetime.combine(d, s0.replace(tzinfo=None).time()).replace(tzinfo=tz)

    # jump close to the window instead of walking years of history (COUNT is kept by counting the skipped ones)
    gap = (start.astimezone(tz).date() - s0.date()).days
    per = {'DAILY': 1, 'WEEKLY': 7, 'MONTHLY': 28, 'YEARLY': 365}.get(freq, 1) * step
    i = max(0, gap // per - 2) if gap > 0 else 0
    if freq == 'MONTHLY': i = max(0, (gap // 31) // step - 2) if gap > 0 else 0
    n = i * (len(byday) if freq == 'WEEKLY' and byday else 1)
    limit += i
    while i < limit:
        if freq == 'DAILY':
            if not emit(at(s0.date() + dt.timedelta(days=i * step))): break
        elif freq == 'WEEKLY':
            week0 = s0.date() - dt.timedelta(days=s0.weekday()) + dt.timedelta(weeks=i * step)
            wds = sorted(DAYS.index(d[-2:]) for d in byday) if byday else [s0.weekday()]
            stop = False
            for wd in wds:
                if not emit(at(week0 + dt.timedelta(days=wd))): stop = True; break
            if stop: break
        elif freq == 'MONTHLY':
            y, m = add_months(s0.date(), i * step)
            if byday:
                mt = re.fullmatch(r'(-?\d)?([A-Z]{2})', byday[0])
                d = nth_weekday(y, m, DAYS.index(mt.group(2)), int(mt.group(1) or 1)) if mt else None
            else:
                day = int(rule.get('BYMONTHDAY', s0.day))
                try: d = dt.date(y, m, day)
                except ValueError: d = None          # e.g. the 31st in a 30-day month is skipped, like Google
            if d and not emit(at(d)): break
        elif freq == 'YEARLY':
            try: d = s0.date().replace(year=s0.year + i * step)
            except ValueError: d = None
            if d and not emit(at(d)): break
        else:
            break
        i += 1
    return out


def events_between(text, start, end, tz):
    """[{'title','start','end','all_day','location'}] sorted, in `tz`."""
    evs = parse(text, tz)
    moved = {}
    for e in evs:
        if e.get('recurrence_id') and e.get('uid'):
            moved.setdefault(e['uid'], set()).add(e['recurrence_id'].astimezone(UTC))
    out = []
    for e in evs:
        if e.get('status') == 'CANCELLED' and not e.get('recurrence_id'): continue
        if e.get('rrule') and e.get('uid') in moved:
            e['exdates'] |= moved[e['uid']]
        if e.get('status') == 'CANCELLED': continue
        length = (e.get('end') or e['start'] + (dt.timedelta(days=1) if e.get('all_day') else dt.timedelta(hours=1))) - e['start']
        for s in occurrences(e, start, end):
            out.append({'title': e.get('title') or '(no title)', 'start': s.astimezone(tz), 'end': (s + length).astimezone(tz),
                        'all_day': bool(e.get('all_day')), 'location': e.get('location', '')})
    return sorted(out, key=lambda x: (x['start'], x['title']))


def clashes(events):
    """Pairs of timed events that overlap."""
    timed = [e for e in events if not e['all_day']]
    out = []
    for i, a in enumerate(timed):
        for b in timed[i + 1:]:
            if b['start'] < a['end'] and a['start'] < b['end']: out.append((a, b))
    return out
