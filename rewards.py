"""🏆 Pick'em rewards: roles that move every week, so winners stand out in the server.

Called by contest.py right after a week's results are posted. Uses the contest bot (needs **Manage Roles**; its own
role must sit above these roles, which is automatic for roles it creates). Never breaks the contest: any failure is
printed and skipped.
  * 🏆 Week N Champ (gold): the week's top scorer(s). The role is renamed each week and moves to the new winners.
  * 🥇 Season Leader / 🥈 Season #2 / 🥉 Season #3 (gold, silver, bronze names): this season's points, ties share.
  * 🔥 Hot Streak (ember): scored at or above the week's average in each of the last 3 finished weeks.
Roles are found by a fixed tag kept in the state (their ids), so you can rename or recolor them in Discord safely.
"""
ROLES = {
    'champ':   {'name': '🏆 Week Champ', 'color': 0xF2C230, 'hoist': True},
    'gold':    {'name': '🥇 Season Leader', 'color': 0xF2C230, 'hoist': False},
    'silver':  {'name': '🥈 Season #2', 'color': 0xC9D1D9, 'hoist': False},
    'bronze':  {'name': '🥉 Season #3', 'color': 0xCD8A4E, 'hoist': False},
    'streak':  {'name': '🔥 Hot Streak', 'color': 0xFF7A59, 'hoist': False},
}
STREAK_WEEKS = 3


def finished_weeks(s):
    """Week keys whose results have been posted, oldest first."""
    return [k for k, w in sorted(s['weeks'].items(), key=lambda kv: kv[1].get('posted', '')) if w.get('leaderboard')]


def winners(s, key):
    scores = [(pl['weeks'][key], uid) for uid, pl in s['players'].items() if key in pl['weeks']]
    if not scores:
        return set()
    best = max(p for p, _ in scores)
    return {uid for p, uid in scores if p == best and best > 0}


def season_points(s, season):
    """{uid: points} in one NFL season (week keys start with the season: '2026-2-14')."""
    return {uid: pl['seasons'][season]['points'] for uid, pl in s['players'].items() if season in pl.get('seasons', {})}


def podium(s, season):
    """{'gold': {...}, 'silver': {...}, 'bronze': {...}} by this season's points (ties share a place, zero points get nothing)."""
    points = season_points(s, season)
    pts = sorted({p for p in points.values() if p > 0}, reverse=True)
    out = {'gold': set(), 'silver': set(), 'bronze': set()}
    for place, p in zip(('gold', 'silver', 'bronze'), pts[:3]):
        out[place] = {uid for uid, q in points.items() if q == p}
    return out


def hot_streak(s, key=None, weeks=STREAK_WEEKS):
    done = finished_weeks(s)
    if key and key not in done:
        done.append(key)                 # the week being posted right now counts
    done = done[-weeks:]
    if len(done) < weeks:
        return set()
    hot = None
    for key in done:
        scores = {uid: pl['weeks'][key] for uid, pl in s['players'].items() if key in pl['weeks']}
        if not scores:
            return set()
        avg = sum(scores.values()) / len(scores)
        above = {uid for uid, p in scores.items() if p >= avg and p > 0}
        hot = above if hot is None else hot & above
    return hot or set()


def week_number(label):
    digits = ''.join(ch if ch.isdigit() else ' ' for ch in label or '').split()
    return digits[-1] if digits else ''


def apply(api, s, key, guild_id):
    """Create/rename the roles and move them to this week's people. Returns a short report dict."""
    rs = s.setdefault('reward_roles', {})
    have = {r['id']: r for r in api('GET', '/guilds/%s/roles' % guild_id)}
    for tag, spec in ROLES.items():
        name = spec['name']
        if tag == 'champ':
            n = week_number(s['weeks'][key].get('label'))
            name = '🏆 Week %s Champ' % n if n else spec['name']
        rid = rs.get(tag)
        if rid not in have:
            r = api('POST', '/guilds/%s/roles' % guild_id, {'name': name, 'color': spec['color'], 'hoist': spec['hoist'],
                                                           'mentionable': False, 'permissions': '0'})
            rs[tag] = r['id']
        elif tag == 'champ' and have[rid]['name'] != name:
            api('PATCH', '/guilds/%s/roles/%s' % (guild_id, rid), {'name': name})
    want = {'champ': winners(s, key), 'streak': hot_streak(s, key)}
    want.update(podium(s, str(key).split('-')[0]))
    held = s.setdefault('reward_holders', {})
    report = {}
    for tag, people in want.items():
        rid = rs[tag]
        before = set(held.get(tag, []))
        for uid in before - people:
            try:
                api('DELETE', '/guilds/%s/members/%s/roles/%s' % (guild_id, uid, rid))
            except RuntimeError as e:
                print('reward: could not remove', tag, 'from', uid, str(e)[:120])
        for uid in people - before:
            try:
                api('PUT', '/guilds/%s/members/%s/roles/%s' % (guild_id, uid, rid))
            except RuntimeError as e:
                print('reward: could not give', tag, 'to', uid, str(e)[:120])
        held[tag] = sorted(people)
        report[tag] = len(people)
    return report


def announce(s, key):
    """One line for the results message naming the new role holders, or ''."""
    held = s.get('reward_holders') or {}
    bits = []
    if held.get('champ'):
        bits.append('🏆 Week %s Champ: %s' % (week_number(s['weeks'][key].get('label')) or '',
                                              ', '.join('<@%s>' % u for u in held['champ'])))
    if held.get('streak'):
        bits.append('🔥 Hot Streak: %s' % ', '.join('<@%s>' % u for u in held['streak']))
    return ('\n' + ' · '.join(bits)) if bits else ''
