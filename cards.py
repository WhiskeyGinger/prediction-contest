"""Odds & Ends picture cards for this repo: a scoreboard card for crunch-time alerts and a leaderboard card for the
weekly Pick'em results. Built on cardkit.py (shared with the other scanners). Team colors come from ESPN's own
scoreboard data (team.color); there are no team or league logos."""
import cardkit as K

FALLBACK = ('#1f4d1f', '#2b2b2b')
PILL = {'crunch': 'CRUNCH TIME', 'ot': 'OVERTIME', 'upset': 'UPSET WATCH', 'final': 'FINAL'}
LEAGUE = {'nfl': 'NFL', 'ncaaf': 'COLLEGE FOOTBALL', 'nba': 'NBA'}

def _color(t, i):
    c = str(t.get('color') or '').strip().lstrip('#')
    return '#' + c if len(c) == 6 and all(ch in '0123456789abcdefABCDEF' for ch in c) else FALLBACK[i]

def scoreboard_html(g, kind, status='', note=''):
    """Card for one game alert. `g` is a crunch.parse() game; `status` e.g. '4th quarter · 3:12 left'."""
    a, h = g['away'], g['home']
    ca, ch = _color(a, 0), _color(h, 1)
    bg = 'linear-gradient(112deg,%s 0%%,%s 46%%,%s 54%%,%s 100%%)' % (K.shade(ca, .55), K.shade(ca, .35), K.shade(ch, .45), K.shade(ch, .25))
    lead = 'away' if a['score'] > h['score'] else 'home' if h['score'] > a['score'] else None
    def side(t, key):
        cls = 'grn' if lead == key or (kind == 'final' and lead == key) else ''
        return ('<div style="flex:1;text-align:%s"><div class="big" style="font-size:96px;line-height:1">%s</div>'
                '<div class="src m" style="font-size:22px">%s</div><div class="num m %s" style="font-size:110px;line-height:1.05;text-align:%s">%d</div></div>'
                % ('left' if key == 'away' else 'right', K.esc(t.get('abbr') or ''), K.esc(str(t.get('name') or '').upper()), cls,
                   'left' if key == 'away' else 'right', int(t.get('score') or 0)))
    body = ('<div class="row" style="margin-top:22px"><div class="kind">%s</div><div class="when">%s</div></div>'
            '<div style="display:flex;align-items:flex-end;gap:30px;margin-top:22px">%s<div class="src m" style="font-size:34px;padding-bottom:40px">@</div>%s</div>'
            % (K.esc(status or ''), K.esc(note or ''), side(a, 'away'), side(h, 'home')))
    tv = K.esc(g.get('tv') or '')
    return K.page(body, LEAGUE.get(g.get('league'), str(g.get('league') or '').upper()), PILL.get(kind, kind.upper()), bg=bg,
                  foot_left=('ON %s' % tv) if tv else 'LIVE SCORES', foot_right='Odds & Ends · Crunch Time')

def leaderboard_html(label, rows, week_line=''):
    """Card for the weekly results: rows = [(name, points, accuracy or None)] in order, top 5 shown."""
    items = []
    for i, (name, pts, acc) in enumerate(rows[:5]):
        items.append('<div class="box" style="padding:14px 28px;margin-bottom:10px"><div class="big" style="font-size:30px;max-width:640px">'
                     '<span class="gold m" style="margin-right:18px">%d</span>%s</div><div class="num grn m" style="font-size:32px">%d pt%s'
                     '<span class="note m" style="margin-left:14px">%s</span></div></div>'
                     % (i + 1, K.esc(name), pts, '' if pts == 1 else 's', ('%d%%' % acc) if acc is not None else ''))
    if not items: items.append('<div class="box"><div class="big" style="font-size:30px">No votes yet: get your picks in</div></div>')
    body = ('<div class="row" style="margin-top:18px"><div class="kind">%s Pick\'em</div><div class="when">%s</div></div>'
            '<div class="sub" style="margin:6px 0 14px">Season leaderboard</div>%s' % (K.esc(label), K.esc(week_line), ''.join(items)))
    return K.page(body, "NFL PICK'EM", 'RESULTS', height=720, foot_left='Just for fun · no money', foot_right='Odds & Ends')
