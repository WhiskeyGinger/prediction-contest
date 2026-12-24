"""🏘️ Community kit, run inside the 🥃 Whisk3y bot's loop (whisk3y_bot.py). Five jobs:

  * 📋 Mod log (every 5 min) → #mod-log: joins (with account age: brand-new accounts are a raid sign), leaves, kicks,
    bans, timeouts, role and channel changes, new webhooks and bots — anything not done by the owner or our bot.
    Joins and leaves need the Odds & Ends bot's **Server Members Intent**. (Deleted or edited messages can't be logged:
    that needs an always-online bot.) Discord's own AutoMod alerts land in #mod-log by themselves (protect.py).
  * ❓ Ask Barkeep (every few seconds) → #❓┃ask-barkeep: any member asks, Whisk3y answers in plain English with
    read-only lookups (what a channel does, how picks and paper trades work, current results). Never advice, never
    changes anything, never mentions private channels. Capped per day (ASK_DAILY_MAX, default 40; 5 per member) since
    each answer uses the Claude API key.
  * 🎫 Tickets (every few seconds) → #🎫┃support: a member writes there; the Odds & Ends bot opens a private thread with
    just them and the owner, moves their message in, removes it from the channel and tells the owner in 🥃┃whisk3y.
  * ⭐ Levels (every 5 min): 1 XP per message in 💬 COMMUNITY (at most one a minute), roles 💬 Chatter (25),
    ⭐ Regular (100), 👑 Legend (500), with a shout-out in #general.
  * 🔗 Invite rewards (every 5 min): counts whose invite links bring people in; roles 🥉 Recruiter (3),
    🥈 Ambassador (10), 🥇 Top Recruiter (25) with a shout-out in #general. (Members need Create Invite: Server
    change action=invites turns it on.)
  * 👀 Watchlists (commands every few seconds, matching every 2 min): in #❓┃ask-barkeep a member types
    "follow NVDA", "follow Steelers", "follow $PEPE" or a coin/wallet address ("unfollow …", "my list"). When it shows
    up in an alert (stocks: insider and Congress buys; teams: Kalshi picks, crunch time, live scores; coins and wallets:
    the 🐸 CRYPTO channels), Whisk3y DMs them a link. Free (no AI), up to 20 items and 30 DMs a day per member.
  * 🏁 Paper league (every 2 min): the bot puts a 🎯 under each Kalshi pick post and each 🎓 graduate alert. A member
    who taps 🎯 in time (1 hour for Kalshi, 10 minutes for graduates, so nobody joins after the result is clear)
    follows those picks with $10 paper each; their profit is the scanner's own result. A leaderboard is kept in
    #🏁┃league (top member gets 🏁 League Leader); "my league" in #❓┃ask-barkeep shows your own record.
  * 📚 Weekly lesson (Sundays from 10 AM Central) → #📚┃learn: one short beginner lesson a week (what Kalshi is, how
    to read a pick, limit orders, paper trading, meme coin risks, rug pulls, insider buys…), in order, then repeats.
  * 📸 Weekly share card (Sundays from 6 PM Central) → 🥃┃whisk3y: a picture card of the week's results plus a ready-made
    caption, for the owner to post on X, TikTok or Instagram.
  * 🗳️ Weekly poll (Mondays from 10 AM Central) → #💡┃suggestions: "What should Odds & Ends build next?"; last week's
    result goes to the owner in 🥃┃whisk3y.

  * 🛡️ Guard (guard.py, every 2 min): anti-nuke, raid lockdown, 🌱 new-account gate, 🚩 alt flags, 👋 welcome DMs.

State (XP, member list, last audit entry) is a JSON file attached to one message in the private #mod-log; its id is in
#mod-log's topic. Nothing members write is printed in this public repo's log.
"""
import datetime as dt
import json
import re
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

import founders

from health import find_section, norm_channel

CT = ZoneInfo('America/Chicago')
STATE_FILE = 'community-state.json'
STATE_RE = re.compile(r'state (\d+)')
VIEW, SEND, EMBED, HISTORY, REACT = 1 << 10, 1 << 11, 1 << 14, 1 << 16, 1 << 6
START_HERE, COMMUNITY_SECTION = 'START HERE', 'COMMUNITY'   # no emojis in names (owner, 2026-12-18)
OLD_NAMES = {'ask-barkeep': 'ask-whisk3y'}
ASK = ('ask-barkeep', 'ask-barkeep', COMMUNITY_SECTION,
       '❓ Ask Barkeep anything about this server: what a channel does, how picks and paper trades work, what a term means. '
       '👀 Type "follow NVDA", "follow Steelers" or "follow $PEPE" to get a DM when it shows up in an alert. Not financial advice.')
SUPPORT = ('support', 'support', START_HERE,
           '🎫 Need help or want to report something? Write here: a private ticket opens with just you and the owner.')
SUPPORT_INTRO = ('🎫 **Need help?** Write your question or report in this channel. I\'ll open a **private ticket** right away that only '
                 'you and the owner can see, and move your message there. (Your message disappears from here; that\'s normal.)')
LEVELS = [(25, '💬 Chatter', 0x5DADE2), (100, '⭐ Regular', 0xF2C230), (500, '👑 Legend', 0xB57EDC)]
RECRUIT = [(3, '🥉 Recruiter', 0xCD8A4E), (10, '🥈 Ambassador', 0xC9D1D9), (25, '🥇 Top Recruiter', 0xF2C230)]
XP_GAP = 60                                          # seconds: at most one XP per member per minute
ASK_DAILY, ASK_PER_MEMBER, ASK_WINDOW = 40, 5, 1800  # answers a day, per member a day, seconds a question stays answerable
WATCH_MAX, DM_MAX = 20, 30
LEARN = ('learn', 'learn', START_HERE,
         'One short lesson a week for beginners: reading token cards, liquidity, rug pulls, paper trading. Ask follow-ups in #ask-barkeep.')
LESSONS = [
    ('How to read a token card', '**Market cap** is the coin\'s total value at the current price. **Liquidity** is the money in its trading pool. '
     '**Volume** is how much was traded in that time. Look at all three together, never at the price alone.',
     'A big market cap with little liquidity means you may not be able to sell at the price you see.'),
    ('Why liquidity matters most', 'When you sell, the money comes out of the coin\'s **liquidity pool**. In a small pool even a small sale pushes the price '
     'down, and if the pool is pulled, the coin can\'t be sold at all.', 'Check liquidity before you look at anything else.'),
    ('The contract address is the only real name', 'Anyone can launch a coin with the same name and picture. The long **contract address** is the only true ID, '
     'so compare all of it, not just the first letters.', 'Copy the address from our card. Never from a reply or a DM.'),
    ('What "paper trading" means', 'Every graduate alert we post is "bought" with a pretend $10 at the posted price, fees included, and '
     'sold by fixed rules. It\'s how we test honestly: wins **and** losses are tracked, nothing is deleted.',
     'Want to try yourself? Tap 🎯 under a graduate alert to join the 🏁 paper league.'),
    ('Why one result means nothing', 'A pick with 60% chance still loses 4 times in 10. Judging a system by one night is like judging a '
     'coin by one flip. What matters is the record over **hundreds** of calls.',
     'Tip: watch the record, not the last pick.'),
    ('Bankroll basics', 'Never risk money you need. Pros bet the **same small amount** each time (1 "unit", e.g. 1–2% of their bankroll) '
     'and never chase losses by betting bigger.', 'Our paper trades use 1 unit = $10 so the record is easy to follow.'),
    ('What a volume spike tells you', 'A **volume spike** means a coin is suddenly traded far more than in the hour before. It shows attention, not quality: '
     'it can be real buyers, a few bots trading with each other, or the end of a run.', 'A spike can be over in minutes. Check the time on the card first.'),
    ('Several wallets, one coin', 'When two or more wallets we follow buy the same coin within minutes, we call it **confluence**. It is worth a look, but two wallets '
     'can belong to one person.', 'They can also sell before you see the post.'),
    ('What is a meme coin?', 'Meme coins are crypto tokens with no business behind them: the price is pure attention. Most go to **zero**, '
     'a few go up 10x or more. On Solana, thousands launch every day on Pump.fun.', 'Only ever use money you can lose completely.'),
    ('Rug pulls and how we spot them', 'A **rug pull** is when the people behind a coin dump it on buyers. Warning signs: a few wallets '
     'holding most of the supply, groups of linked wallets, unlocked liquidity, wallets with a history of rugs.',
     'That\'s what 🕵️ rug-wallets tracks, and why our 🎓 graduate alerts run safety checks first.'),
    ('Smart money and proven creators', '🧠 **Smart money** = wallets that keep buying coins early before they run. 🏅 **Proven creators** = '
     'coin makers whose coins keep doing well. Both are data we collect to make the scanners smarter over time.',
     'Following one wallet blindly is risky; patterns across many are what count.'),
    ('Our rules for every alert', 'Everything here is **research and paper-tracked, never financial advice**. We show losses, explain '
     'every pick, and say when something is still a test (🧪).', 'Questions? Ask in #❓┃ask-barkeep. Problems? #🎫┃support.'),
]
TARGET = '🎯'
LEAGUE_WINDOW = {'kalshi-picks': 60, 'graduates': 10}          # minutes after posting that 🎯 still counts
LEAGUE = ('league', 'league', COMMUNITY_SECTION,
          '🏁 Paper league: tap 🎯 under a graduate alert (within 10 minutes) to follow it with $10 '
          'paper. Leaderboard below, updated automatically. Not real money, not advice.')
BOARD_V = 2                                          # raise when the empty board's text changes: it is then edited once
LEADER_ROLE = ('🏁 League Leader', 0x3BA55C)
MY_LEAGUE = re.compile(r'^\s*(my\s+league|league|my\s+record)\s*\??\s*$', re.I)
PICK_LINE = re.compile(r'\*\*(?:Not: )?(.+?) — (YES|NO) at (\d+)¢\*\*')
PUMP_MINT = re.compile(r'pump\.fun/(?:coin/)?([1-9A-HJ-NP-Za-km-z]{32,44})')
WATCH_CHANNELS = {'stock': {'insider-buys', 'congress-trades'},
                  'team': {'kalshi-picks', 'crunch-time', 'live-scores', 'pickem-contest'},
                  'coin': {'graduates', 'rug-wallets', 'smart-money', 'proven-creators'}}
WATCH_CMD = re.compile(r'^\s*(follow|unfollow|watch|unwatch)\s+(?:(stock|team|coin|wallet)\s+)?(.{1,60}?)\s*$', re.I)
LIST_CMD = re.compile(r'^\s*(my\s+(?:list|watchlist|follows)|watchlist|following)\s*\??\s*$', re.I)
ADDRESS = re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')
IDEAS = [('✈️', 'Flight deal alerts'), ('🏷️', 'Price-drop watchlist'), ('🤖', 'Daily AI news briefing'), ('💼', 'Job board'),
         ('📊', 'Daily stock market movers'), ('🎟️', 'Ticket price drops for big games')]
AUDIT = {20: '👢 {t} was kicked', 22: '🔨 {t} was banned', 23: '♻️ {t} was unbanned', 28: '🤖 bot {t} was added',
         10: '➕ channel #{t} was created', 12: '🗑️ channel #{t} was deleted', 30: '➕ role {t} was created',
         32: '🗑️ role {t} was deleted', 50: '🪝 webhook {t} was created', 52: '🗑️ webhook {t} was deleted',
         25: '🎭 {t}\'s roles changed', 24: '⏳ {t} was timed out', 1: '⚙️ server settings changed'}


def snow_ms(i):
    return (int(i) >> 22) + 1420070400000


def account_days(uid, now_ms):
    return int((now_ms - snow_ms(uid)) / 86400000)


def level_for(xp, ladder=None):
    out = None
    for need, name, color in ladder or LEVELS:
        if xp >= need:
            out = (need, name, color)
    return out


def classify(kind, text):
    """('stock'|'team'|'coin', value) for a follow request, or None if it can't be followed."""
    t = text.strip().strip('.!?')
    if kind in ('coin', 'wallet') or ADDRESS.match(t) or t.startswith('$') and kind != 'stock':
        return ('coin', t if ADDRESS.match(t) else '$' + t.lstrip('$').upper()) if len(t.lstrip('$')) >= 2 else None
    if kind == 'stock' or re.fullmatch(r'[A-Z]{1,5}(\.[A-Z])?', t):
        return ('stock', t.upper()) if re.fullmatch(r'[A-Za-z]{1,5}(\.[A-Za-z])?', t) else None
    return ('team', t) if len(t) >= 3 else None


def alert_text(m):
    """Everything a member could see in an alert: text, embeds, link and button URLs."""
    parts = [m.get('content') or '']
    for e in m.get('embeds') or []:
        parts += [e.get('title') or '', e.get('description') or '', e.get('url') or '', (e.get('author') or {}).get('name') or '']
        parts += ['%s %s' % (f.get('name', ''), f.get('value', '')) for f in e.get('fields') or []]
    for row in m.get('components') or []:
        parts += [b.get('url') or '' for b in row.get('components') or []]
    return '\n'.join(parts)


def watch_hits(item, text):
    kind, v = item['k'], item['v']
    if kind == 'stock':
        return re.search(r'(?<![A-Za-z0-9])\$?%s(?![A-Za-z0-9])' % re.escape(v), text) is not None
    if kind == 'team':
        return re.search(r'(?<![A-Za-z])%s(?![A-Za-z])' % re.escape(v), text, re.I) is not None
    if ADDRESS.match(v):
        return v in text
    return re.search(r'(?<![A-Za-z0-9])%s(?![A-Za-z0-9])' % re.escape(v), text, re.I) is not None


def league_refs(chan_key, m):
    """What a 🎯 on this post follows: [('kalshi', label, side, cents)] or [('meme', mint)]."""
    if chan_key == 'kalshi-picks':
        return [('kalshi', a, b, int(c)) for e in m.get('embeds') or [] for a, b, c in PICK_LINE.findall(e.get('description') or '')]
    found = PUMP_MINT.findall(alert_text(m))
    return [('meme', found[0])] if found else []


def resolve(ref, at_ms, kalshi_trades, meme_rows):
    """(status, pnl per $10) of one followed pick from the scanner's own ledger; ('missing', None) if not found."""
    if ref[0] == 'kalshi':
        _, label, side, cents = ref
        best = None
        for t in kalshi_trades:
            if t.get('label') != label or t.get('side') != side or round(100 * (t.get('price') or 0)) != cents:
                continue
            try:
                gap = abs(dt.datetime.fromisoformat(t['opened_at']).timestamp() * 1000 - at_ms)
            except (KeyError, ValueError):
                continue
            if gap < 3 * 3600 * 1000 and (best is None or gap < best[0]):
                best = (gap, t)
        if not best:
            return 'missing', None
        t = best[1]
        if t.get('status') in ('won', 'lost') and t.get('pnl') is not None:
            return t['status'], round(t['pnl'] * 10.0 / (t.get('cost') or 10), 2)
        return 'open', None
    rows = [r for r in meme_rows if r.get('mint') == ref[1]]
    if not rows:
        return 'missing', None
    r = min(rows, key=lambda r: abs(_ms(r['at']) - at_ms))
    return (r['result'], r['pnl']) if r['result'] in ('won', 'lost') else ('open', None)


def _ms(iso):
    try:
        return dt.datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp() * 1000
    except (ValueError, AttributeError):
        return 0


def league_table(league, names, kalshi_trades, meme_rows):
    """[(uid, name, wins, losses, open, profit)] best first."""
    out = []
    for uid, entries in league.items():
        w = l = o = 0
        pnl = 0.0
        for e in entries.values():
            for ref in e['refs']:
                st, p = resolve(tuple(ref), e['t'], kalshi_trades, meme_rows)
                if st == 'won':
                    w += 1; pnl += p
                elif st == 'lost':
                    l += 1; pnl += p
                elif st == 'open':
                    o += 1
        out.append((uid, names.get(uid, 'member'), w, l, o, round(pnl, 2)))
    return sorted(out, key=lambda r: (-r[5], -(r[2] + r[3])))


def blank():
    return {'audit_last': None, 'members': None, 'xp': {}, 'chan_last': {}, 'poll_week': None, 'poll_msg': None,
            'invites': None, 'recruits': {}, 'card_week': None, 'watch': {}, 'alert_last': {}, 'dms': {},
            'league': {}, 'names': {}, 'board_msg': None, 'leader': None, 'lesson_week': None, 'lesson_no': 0, 'posts': [], 'posts_no': 0}


class Community:
    def __init__(self, main, whisk, owner, me, gid, ctx=None, log=print, clock=time.time, env=None):
        self.main, self.whisk, self.owner, self.me, self.gid = main, whisk, owner, me, gid
        self.ctx, self.log, self.clock = ctx, log, clock
        env = env or {}
        self.ask_daily = int(env.get('ASK_DAILY_MAX') or ASK_DAILY)
        self.env = env
        self.state, self.state_mid, self.modlog = blank(), None, None
        self.ask_ch = self.support_ch = self.whisk_ch = self.league_ch = self.learn_ch = None
        self.last_board = 0
        self.done = set()                                # message ids handled in this run
        self.members_ok = True
        self.last_slow = 0
        import guard
        self.guard = guard.Guard(self, env)

    # --- setup ------------------------------------------------------------------------------------------------------
    def setup(self, chans, whisk_ch):
        self.whisk_ch = whisk_ch
        self.modlog = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == 'mod-log'), None)
        self.ask_ch = self.ensure(chans, ASK, slow=30)
        if self.ask_ch and 'follow' not in (self.ask_ch.get('topic') or ''):
            try:
                self.main('PATCH', '/channels/%s' % self.ask_ch['id'], {'topic': ASK[3]})
            except RuntimeError:
                pass
        self.support_ch = self.ensure(chans, SUPPORT, slow=60, intro=SUPPORT_INTRO)
        self.league_ch = self.ensure(chans, LEAGUE, slow=0, read_only=True)
        self.learn_ch = self.ensure(chans, LEARN, slow=0, read_only=True)
        if self.modlog:
            self.load_state()

    def ensure(self, chans, spec, slow, intro=None, read_only=False):
        key, name, section, topic = spec
        c = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == key), None)
        old = None if c else next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == OLD_NAMES.get(key)), None)
        if old:                                          # renamed 2026-12-23: same channel, id and history
            try:
                self.main('PATCH', '/channels/%s' % old['id'], {'name': name, 'topic': topic})
                self.log('renamed #%s' % key)
            except RuntimeError as e:
                self.log('could not rename #%s: %s' % (key, str(e)[:80]))
            return dict(old, topic=topic)
        if c:
            return c
        cat = find_section(chans, section)
        ow = [{'id': self.me, 'type': 1, 'allow': str(VIEW | SEND | EMBED | HISTORY | REACT), 'deny': '0'}]
        if read_only:
            ow.insert(0, {'id': self.gid, 'type': 0, 'allow': str(VIEW | HISTORY | REACT), 'deny': str(SEND)})
            ow.append({'id': self.main_id(), 'type': 1, 'allow': str(VIEW | SEND | EMBED | HISTORY), 'deny': '0'})
        body = {'name': name, 'type': 0, 'topic': topic, 'rate_limit_per_user': slow, 'permission_overwrites': ow}
        if cat:
            body['parent_id'] = cat['id']
        c = self.main('POST', '/guilds/%s/channels' % self.gid, body)
        if intro:
            self.main('POST', '/channels/%s/messages' % c['id'], {'content': intro, 'allowed_mentions': {'parse': []}})
        self.log('created #%s' % key)
        return c

    def load_state(self):
        m = STATE_RE.search(self.modlog.get('topic') or '')
        if m:
            try:
                msg = self.main('GET', '/channels/%s/messages/%s' % (self.modlog['id'], m.group(1)))
                att = next((a for a in msg.get('attachments') or [] if a.get('filename') == STATE_FILE), None)
                if att:
                    req = urllib.request.Request(att['url'], headers={'User-Agent': 'Whisk3y'})
                    with urllib.request.urlopen(req, timeout=30) as r:
                        self.state = dict(blank(), **json.loads(r.read().decode()))
                    self.state_mid = msg['id']
                    return
            except (RuntimeError, urllib.error.URLError, ValueError, OSError) as e:
                self.log('community state unreadable (%s); starting fresh' % type(e).__name__)
        blob = json.dumps(self.state).encode()
        msg = self.main.with_file('POST', '/channels/%s/messages' % self.modlog['id'],
                                  {'content': '📋 Mod log is on. (The file below is the community state: XP, members. Don\'t delete it.)'},
                                  STATE_FILE, blob)
        self.state_mid = msg['id']
        topic = re.sub(r'\s*·?\s*state \d+', '', self.modlog.get('topic') or 'Mod log: joins, leaves, bans, AutoMod alerts.')
        self.main('PATCH', '/channels/%s' % self.modlog['id'], {'topic': (topic + ' · state %s' % msg['id'])[:1024]})

    def save_state(self):
        if self.state_mid:
            self.main.with_file('PATCH', '/channels/%s/messages/%s' % (self.modlog['id'], self.state_mid),
                                {'content': '📋 Mod log is on. (The file below is the community state: XP, members. Don\'t delete it.)'},
                                STATE_FILE, json.dumps(self.state).encode())

    def say_modlog(self, lines):
        if self.modlog and lines:
            text = '\n'.join(lines)
            for i in range(0, len(text), 1900):
                self.main('POST', '/channels/%s/messages' % self.modlog['id'], {'content': text[i:i + 1900], 'allowed_mentions': {'parse': []}})

    # --- every few seconds: ask + tickets ------------------------------------------------------------------------------
    def fast(self):
        if self.support_ch:
            self.tickets()
        if self.ask_ch and self.ctx and self.ctx.key:
            self.ask()

    def tickets(self):
        msgs = self.main('GET', '/channels/%s/messages?limit=20' % self.support_ch['id']) or []
        for m in sorted(msgs, key=lambda m: int(m['id'])):
            a = m.get('author') or {}
            if a.get('bot') or a.get('id') == self.owner or m['id'] in self.done or m.get('type') not in (0, 19):
                continue
            if any(r.get('me') for r in m.get('reactions') or []):
                continue                                       # handled earlier (its removal had failed)
            self.done.add(m['id'])
            name = a.get('global_name') or a.get('username') or 'member'
            th = self.main('POST', '/channels/%s/threads' % self.support_ch['id'],
                           {'name': ('🎫 ' + name)[:90], 'type': 12, 'invitable': False, 'auto_archive_duration': 10080})
            for uid in (a['id'], self.owner):
                if uid:
                    try:
                        self.main('PUT', '/channels/%s/thread-members/%s' % (th['id'], uid))
                    except RuntimeError:
                        pass
            text = (m.get('content') or '(no text)')[:1500]
            self.main('POST', '/channels/%s/messages' % th['id'], {
                'content': '🎫 <@%s> thanks for reaching out! This private ticket is just you and the owner.\n> %s\n\nThe owner will answer here.'
                           % (a['id'], text.replace('\n', '\n> ')),
                'allowed_mentions': {'users': [u for u in (a['id'], self.owner) if u]}})
            try:
                self.main('DELETE', '/channels/%s/messages/%s' % (self.support_ch['id'], m['id']))
            except RuntimeError:
                try:
                    self.main('PUT', '/channels/%s/messages/%s/reactions/%%E2%%9C%%85/@me' % (self.support_ch['id'], m['id']))
                except RuntimeError:
                    pass
            if self.whisk_ch:
                self.whisk('POST', '/channels/%s/messages' % self.whisk_ch['id'],
                           {'content': '🎫 New support ticket from **%s**: <#%s>' % (name, th['id']), 'allowed_mentions': {'parse': []}})
            self.log('ticket opened')

    def ask(self):
        now_ms = self.clock() * 1000
        msgs = sorted(self.whisk('GET', '/channels/%s/messages?limit=100' % self.ask_ch['id']) or [], key=lambda m: int(m['id']))
        answered, today, per = set(), 0, {}
        day = dt.datetime.fromtimestamp(now_ms / 1000, CT).date()
        for m in msgs:
            if (m.get('author') or {}).get('id') == self.me and m.get('message_reference'):
                answered.add(m['message_reference'].get('message_id'))
                if (m.get('content') or '').startswith(('👀', '🏁')):
                    continue                                 # watchlist replies don't use the AI or count toward the cap
                if dt.datetime.fromtimestamp(snow_ms(m['id']) / 1000, CT).date() == day:
                    today += 1
                    who = ((m.get('referenced_message') or {}).get('author') or {}).get('id')
                    per[who] = per.get(who, 0) + 1
        for m in msgs:
            a = m.get('author') or {}
            if a.get('bot') or m['id'] in answered or m['id'] in self.done or m.get('type') not in (0, 19):
                continue
            if now_ms - snow_ms(m['id']) > ASK_WINDOW * 1000:
                continue
            self.done.add(m['id'])
            q = (m.get('content') or '').strip()
            if not q:
                continue
            ref = {'message_id': m['id'], 'fail_if_not_exists': False}
            w = self.guard.command(a.get('id'), q) or self.watch_command(a.get('id'), q) or self.league_command(a.get('id'), q)
            if w:
                self.reply(m, w, ref)
                continue
            if today >= self.ask_daily and a.get('id') != self.owner:
                self.reply(m, '⏳ I\'ve answered a lot of questions today. Ask me again tomorrow, or check the 📌 START HERE channels!', ref)
                continue
            if per.get(a.get('id'), 0) >= ASK_PER_MEMBER and a.get('id') != self.owner:
                self.reply(m, '⏳ That\'s your %d questions for today. Ask me again tomorrow!' % ASK_PER_MEMBER, ref)
                continue
            self.reply(m, self.answer(q), ref)
            today += 1
            per[a.get('id')] = per.get(a.get('id'), 0) + 1
            self.log('member question answered')

    def watch_command(self, uid, q):
        """Reply text for follow / unfollow / my list, or None when the message isn't one of those."""
        lst = self.state['watch'].setdefault(uid, [])
        if LIST_CMD.match(q):
            if not lst:
                return '👀 You\'re not following anything yet. Try `follow NVDA`, `follow Steelers` or `follow $PEPE`.'
            return '👀 You follow: ' + ', '.join('%s (%s)' % (i['v'] if len(i['v']) < 20 else i['v'][:6] + '…', i['k']) for i in lst)
        m = WATCH_CMD.match(q)
        if not m:
            return None
        verb, kind, what = m.group(1).lower(), (m.group(2) or '').lower(), m.group(3)
        item = classify(kind, what)
        if not item:
            return '👀 I couldn\'t tell what to follow. Try `follow stock NVDA`, `follow team Steelers` or `follow coin $PEPE`.'
        entry = {'k': item[0], 'v': item[1]}
        if verb in ('unfollow', 'unwatch'):
            keep = [i for i in lst if i['v'].lower() != entry['v'].lower()]
            self.state['watch'][uid] = keep
            return '👀 Stopped following %s.' % entry['v'] if len(keep) < len(lst) else '👀 You weren\'t following %s.' % entry['v']
        if any(i['v'].lower() == entry['v'].lower() for i in lst):
            return '👀 You already follow %s.' % entry['v']
        if len(lst) >= WATCH_MAX:
            return '👀 That\'s %d already, the most you can follow. `unfollow` something first.' % WATCH_MAX
        lst.append(entry)
        where = {'stock': 'insider and Congress buys', 'team': 'crunch time and live scores', 'coin': 'the 🐸 CRYPTO alerts'}[entry['k']]
        self.save_state()
        return '👀 Following **%s** (%s). I\'ll DM you when it shows up in %s. Make sure DMs from server members are on.' % (entry['v'], entry['k'], where)

    def league_command(self, uid, q):
        if not MY_LEAGUE.match(q):
            return None
        mine = {uid: self.state['league'].get(uid) or {}}
        if not mine[uid]:
            return '🏁 You haven\'t followed any picks yet. Tap 🎯 under a graduate alert (within 10 minutes).'
        k, m = self.ledgers()
        _, _, w, l, o, pnl = league_table(mine, self.state['names'], k, m)[0]
        return '🏁 Your paper league: **%d–%d**, %s on $10 picks, %d still open. Leaderboard: <#%s>' % (
            w, l, ('+$%.2f' % pnl) if pnl >= 0 else ('−$%.2f' % -pnl), o, self.league_ch['id'] if self.league_ch else '')

    def ledgers(self):
        """(Kalshi paper trades, meme rows), cached for 10 minutes."""
        if getattr(self, '_ledgers', None) and self.clock() - self._ledgers[0] < 600:
            return self._ledgers[1]
        import record as R
        try:
            k = json.loads(R.gh_raw((self.env.get('STARTER_TOKEN') or '').strip(), 'Kalshi-Formula-6', 'paper_trades.json', 'research-data'))
        except (urllib.error.URLError, ValueError, OSError):
            k = []
        try:
            m = R.meme_rows(R.get(R.MEME_LEDGER))
        except (urllib.error.URLError, OSError):
            m = []
        self._ledgers = (self.clock(), (k, m))
        return k, m

    def league_scan(self):
        """Put 🎯 under new pick posts and record who tapped it in time."""
        chans = self.main('GET', '/guilds/%s/channels' % self.gid) or []
        now_ms = self.clock() * 1000
        me_main = self.main_id()
        for c in chans:
            key = norm_channel(c.get('name'))
            if key not in LEAGUE_WINDOW or c.get('type') not in (0, 5):
                continue
            window = LEAGUE_WINDOW[key] * 60000
            for m in self.main('GET', '/channels/%s/messages?limit=25' % c['id']) or []:
                t = snow_ms(m['id'])
                if now_ms - t > window + 150000:              # a little grace: this check runs every 2 minutes
                    continue
                refs = league_refs(key, m)
                if not refs:
                    continue
                emoji = urllib.request.quote(TARGET)
                if not any(r.get('me') and (r.get('emoji') or {}).get('name') == TARGET for r in m.get('reactions') or []):
                    try:
                        self.main('PUT', '/channels/%s/messages/%s/reactions/%s/@me' % (c['id'], m['id'], emoji))
                    except RuntimeError:
                        pass
                    continue
                users = self.main('GET', '/channels/%s/messages/%s/reactions/%s?limit=100' % (c['id'], m['id'], emoji)) or []
                for u in users:
                    if u.get('bot') or u.get('id') == me_main:
                        continue
                    entries = self.state['league'].setdefault(u['id'], {})
                    if m['id'] not in entries:
                        entries[m['id']] = {'t': t, 'refs': [list(r) for r in refs]}
                        self.state['names'][u['id']] = u.get('global_name') or u.get('username') or 'member'
                        self.log('league: a member followed a post')

    def league_board(self):
        if not self.league_ch or self.clock() - self.last_board < 600:
            return
        if not self.state['league'] and self.state.get('board_msg') and self.state.get('board_v') == BOARD_V:    # no players yet: the empty board is already up
            return
        self.last_board = self.clock()
        k, m = self.ledgers()
        table = league_table(self.state['league'], self.state['names'], k, m)
        rows = [r for r in table if r[2] + r[3] >= 1][:15]
        medal = ['🥇', '🥈', '🥉']
        lines = ['%s **%s** · %d–%d · %s%s' % (medal[i] if i < 3 else '`%2d`' % (i + 1), name[:24], w, l,
                 ('+$%.2f' % p) if p >= 0 else ('−$%.2f' % -p), (' · %d open' % o) if o else '') for i, (uid, name, w, l, o, p) in enumerate(rows)]
        waiting = sum(1 for r in table if r[2] + r[3] == 0)
        embed = {'title': '🏁 Paper league · leaderboard', 'color': 0x3BA55C,
                 'description': ('\n'.join(lines) or ('No results yet: the first followed picks are still open.' if table else
                                 '🏁 **No players yet: be the first!** Tap 🎯 under the next graduate alert.')) + (
                     '\n\n%d more member%s waiting on their first result.' % (waiting, '' if waiting == 1 else 's') if waiting else ''),
                 'fields': [{'name': 'How to play', 'value': 'Tap 🎯 under a graduate alert (within 10 minutes) to '
                             'follow it with $10 paper. Your result is the pick\'s real result. Type `my league` in #❓┃ask-barkeep for yours.'}],
                 'footer': {'text': 'Paper only · not real money · not advice · updates every 10 minutes'}}
        body = {'embeds': [embed], 'allowed_mentions': {'parse': []}}
        mid = self.state.get('board_msg')
        try:
            if mid:
                self.main('PATCH', '/channels/%s/messages/%s' % (self.league_ch['id'], mid), body)
            else:
                raise RuntimeError('no board yet')
        except RuntimeError:
            self.state['board_msg'] = self.main('POST', '/channels/%s/messages' % self.league_ch['id'], body).get('id')
        self.state['board_v'] = BOARD_V
        leader = rows[0][0] if rows and rows[0][5] > 0 else None
        if leader != self.state.get('leader'):
            try:
                roles = {r['name']: r for r in self.main('GET', '/guilds/%s/roles' % self.gid) or []}
                role = roles.get(LEADER_ROLE[0]) or self.main('POST', '/guilds/%s/roles' % self.gid,
                                                              {'name': LEADER_ROLE[0], 'color': LEADER_ROLE[1], 'hoist': True})
                if self.state.get('leader'):
                    self.main('DELETE', '/guilds/%s/members/%s/roles/%s' % (self.gid, self.state['leader'], role['id']))
                if leader:
                    self.main('PUT', '/guilds/%s/members/%s/roles/%s' % (self.gid, leader, role['id']))
                self.state['leader'] = leader
            except RuntimeError as e:
                self.log('league leader role not moved: %s' % str(e)[:100])

    def lesson(self):
        now = dt.datetime.fromtimestamp(self.clock(), CT)
        week = '%d-W%02d' % now.isocalendar()[:2]
        first = not self.state.get('lesson_no')           # an empty #learn gets lesson 1 right away, not next Sunday
        if not self.learn_ch or now.hour < 10 or self.state.get('lesson_week') == week or (now.weekday() != 6 and not first):
            return
        n = self.state.get('lesson_no', 0) % len(LESSONS)
        title, body, tip = LESSONS[n]
        self.main('POST', '/channels/%s/messages' % self.learn_ch['id'], {'embeds': [{
            'title': '📚 Lesson %d · %s' % (n + 1, title), 'description': body, 'color': 0xD4A017,
            'fields': [{'name': '💡 Good to know', 'value': tip}],
            'footer': {'text': 'A new lesson every Sunday · research only, not financial advice'}}], 'allowed_mentions': {'parse': []}})
        if now.weekday() == 6:
            self.state['lesson_week'] = week
        self.state['lesson_no'] = n + 1
        self.log('weekly lesson posted')

    def watch_scan(self):
        """DM members whose follows appear in new alerts."""
        if not any(self.state['watch'].values()):
            return
        chans = self.main('GET', '/guilds/%s/channels' % self.gid) or []
        last = self.state['alert_last']
        day = dt.datetime.fromtimestamp(self.clock(), CT).date().isoformat()
        if self.state['dms'].get('day') != day:
            self.state['dms'] = {'day': day}
        for c in chans:
            key = norm_channel(c.get('name'))
            kinds = [k for k, names in WATCH_CHANNELS.items() if key in names]
            if c.get('type') not in (0, 5) or not kinds:
                continue
            if c['id'] not in last:
                newest = self.main('GET', '/channels/%s/messages?limit=1' % c['id']) or []
                last[c['id']] = newest[0]['id'] if newest else '0'
                continue
            msgs = sorted(self.main('GET', '/channels/%s/messages?after=%s&limit=50' % (c['id'], last[c['id']])) or [], key=lambda m: int(m['id']))
            for m in msgs:
                last[c['id']] = m['id']
                text = alert_text(m)
                for uid, items in self.state['watch'].items():
                    hits = [i for i in items if i['k'] in kinds and watch_hits(i, text)]
                    if hits and self.state['dms'].get(uid, 0) < DM_MAX:
                        self.dm(uid, '👀 **%s** just showed up in <#%s>: https://discord.com/channels/%s/%s/%s' % (
                            ', '.join(i['v'] for i in hits), c['id'], self.gid, c['id'], m['id']))

    def dm(self, uid, text):
        try:
            ch = self.whisk('POST', '/users/@me/channels', {'recipient_id': uid})
            self.whisk('POST', '/channels/%s/messages' % ch['id'], {'content': text[:1900], 'allowed_mentions': {'parse': []}})
            self.state['dms'][uid] = self.state['dms'].get(uid, 0) + 1
            self.log('watchlist DM sent')
        except RuntimeError as e:
            self.log('watchlist DM failed: %s' % str(e)[:80])

    def reply(self, m, text, ref):
        self.whisk('POST', '/channels/%s/messages' % self.ask_ch['id'],
                   {'content': text[:1900], 'message_reference': ref, 'allowed_mentions': {'parse': [], 'replied_user': True}})

    def answer(self, question):
        import whisk3y_bot as B
        ctx = self.ctx
        import barkeep
        system = ('You are 🥃 ' + barkeep.name(self.env) + ', the friendly helper and moderator bot of the Discord server WHISK3Y Intelligence. You are an AI '
                  'bot, not the owner and not a person: say so when asked, and never speak for the owner. You are answering a MEMBER in the public '
                  '#ask-barkeep channel. The server posts automated Solana and Pump.fun research around the clock. Free: news and X posts, '
                  'new launches, near graduation, graduates (paper trades), trending tokens, market overview, delayed premium examples, '
                  'and results. Premium (free for every member during early access; everyone who joins before charging starts keeps it): '
                  'volume spikes, breakouts, proven caller alerts, ultimate meme, top ranked tokens, rising stars, smart money, wallet '
                  'confluence, proven creators, risk alerts, premium chat, and the web dashboard (open it and tap Sign in with Discord; '
                  'steps are in #dashboard-access). Automated Pump Calls are paused. There are no Kalshi picks any more. There is also a '
                  'small sports section with NFL alerts and a pick\'em contest. '
                  'Many members are beginners: explain simply, '
                  'in at most 120 words, friendly. Use the tools to look things up rather than guess. Rules: never give financial '
                  'advice or tell anyone to buy or sell (say research only, not advice); never discuss private channels, the owner\'s '
                  'personal life, other members or how the bots are built; you can\'t change anything; if something needs the owner, '
                  'point them to #🎫┃support.')
        tools = [t for t in B.TOOLS if t['name'] in ('server', 'read_channel', 'results')]
        msgs = [{'role': 'user', 'content': question[:1500]}]
        for _ in range(4):
            try:
                res = ctx.ask(ctx.key, ctx.model, system, msgs, tools=tools, max_tokens=600)
            except Exception:
                return '⚠️ My brain is busy right now. Try again in a minute!'
            content = res.get('content') or []
            text = '\n'.join(b.get('text', '') for b in content if b.get('type') == 'text').strip()
            uses = [b for b in content if b.get('type') == 'tool_use']
            if not uses or res.get('stop_reason') != 'tool_use':
                return text or '🤔 I\'m not sure. Try asking another way!'
            msgs.append({'role': 'assistant', 'content': content})
            out = []
            for u in uses:
                out.append({'type': 'tool_result', 'tool_use_id': u['id'], 'content': self.member_tool(u['name'], u.get('input') or {})[:6000]})
            msgs.append({'role': 'user', 'content': out})
        return '🤔 That one took me too many steps. Try a simpler question!'

    def member_tool(self, name, args):
        """Read-only lookups limited to what members can already see."""
        import whisk3y_bot as B
        try:
            if name == 'server':
                lines = B.t_server(self.ctx, {}).split('\n')
                return '\n'.join(l for l in lines if '| private |' not in l)
            if name == 'read_channel':
                from whisk3y import guild, is_private
                gid, chans = guild(self.main)
                c = B.find_channel(chans, args.get('channel', ''))
                if not c or is_private(c, gid, chans):
                    return 'No public channel by that name.'
                return B.t_read(self.ctx, args)
            if name == 'results':
                if args.get('which') == 'kalshi':
                    return 'Kalshi picks are no longer part of this server.'
                return B.t_results(self.ctx, args)
        except Exception as e:
            return 'Lookup failed (%s).' % type(e).__name__
        return 'Unknown tool.'

    # --- every 5 minutes: mod log, levels, poll ----------------------------------------------------------------------
    def slow(self, force=False):
        if not force and self.clock() - self.last_slow < 120:
            return
        self.last_slow = self.clock()
        before = json.dumps(self.state, sort_keys=True)
        for job in (self.audit, self.invites, self.members, self.levels, self.poll, self.weekly_card, self.watch_scan,
                    self.league_scan, self.league_board, self.lesson, self.guard.tick):
            try:
                job()
            except RuntimeError as e:
                self.log('%s skipped: %s' % (getattr(job, '__name__', 'job'), str(e)[:120]))
        if json.dumps(self.state, sort_keys=True) != before:
            self.save_state()

    def audit(self):
        log = self.main('GET', '/guilds/%s/audit-logs?limit=50' % self.gid) or {}
        entries = sorted(log.get('audit_log_entries') or [], key=lambda e: int(e['id']))
        if not entries:
            return
        last = self.state.get('audit_last')
        self.state['audit_last'] = entries[-1]['id']
        if last is None:
            return                                           # first run: start from now
        users = {u['id']: u.get('global_name') or u.get('username') for u in log.get('users') or []}
        try:
            self.guard.on_audit([e for e in entries if int(e['id']) > int(last)], users)
        except RuntimeError as e:
            self.log('guard audit skipped: %s' % str(e)[:100])
        hooks = {h['id']: h.get('name') for h in log.get('webhooks') or []}
        names = {c['id']: c.get('name') for c in self.main('GET', '/guilds/%s/channels' % self.gid) or []}
        lines = []
        for e in entries:
            if int(e['id']) <= int(last) or e.get('user_id') in (self.owner, self.main_id()):
                continue
            fmt = AUDIT.get(e.get('action_type'))
            if not fmt:
                continue
            t = e.get('target_id') or ''
            target = users.get(t) or hooks.get(t) or names.get(t) or next(
                (c.get('new_value') for c in e.get('changes') or [] if c.get('key') == 'name'), None) or 'something'
            if e.get('action_type') == 24 and not any(c.get('key') == 'communication_disabled_until' for c in e.get('changes') or []):
                continue                                     # member update that isn't a timeout
            who = users.get(e.get('user_id'), 'someone')
            lines.append('%s · by %s%s' % (fmt.format(t=target), who, (' · reason: %s' % e['reason'][:200]) if e.get('reason') else ''))
        self.say_modlog(lines)

    def main_id(self):
        if not hasattr(self, '_main_id'):
            self._main_id = self.main('GET', '/users/@me')['id']
        return self._main_id

    def members(self):
        if not self.members_ok:
            return
        try:
            ms = self.main('GET', '/guilds/%s/members?limit=1000' % self.gid) or []
        except RuntimeError as e:
            if 'Discord 403' in str(e) or 'Discord 50001' in str(e) or '403' in str(e):
                self.members_ok = False
                self.log('joins/leaves off: turn on Server Members Intent for the Odds & Ends bot')
                return
            raise
        now_ms = self.clock() * 1000
        current = {m['user']['id']: (m['user'].get('global_name') or m['user'].get('username'), m['user'].get('bot'))
                   for m in ms if m.get('user')}
        old = self.state.get('members')
        self.state['members'] = {k: v[0] for k, v in current.items()}
        if old is None:
            return
        lines = []
        joined = [m for m in ms if m.get('user') and m['user']['id'] not in old and not m['user'].get('bot')]
        try:
            extra = self.guard.on_joins(joined, now_ms, lambda uid: account_days(uid, now_ms))
        except RuntimeError as e:
            extra = []
            self.log('guard joins skipped: %s' % str(e)[:100])
        for uid, (name, bot) in current.items():
            if uid not in old and not bot:
                days = account_days(uid, now_ms)
                lines.append('📥 **%s** joined · account %d day%s old%s' % (name, days, '' if days == 1 else 's',
                                                                          ' ⚠️ brand-new account' if days < 7 else ''))
        for uid, name in old.items():
            if uid not in current:
                lines.append('📤 **%s** left' % name)
        count = sum(1 for v in current.values() if not v[1])
        lines += extra
        try:                                                 # after the guard, so brand-new accounts are already gated
            lines += founders.sync(self.main, self.gid, ms, self.state, now_ms, self.owner, log=self.log)
        except Exception as e:                               # never stops the join log, guard or levels
            self.log('founders skipped: %s' % str(e)[:120])
        if lines:
            lines.append('👥 %d members now' % count)
        self.say_modlog(lines)

    def levels(self):
        chans = self.main('GET', '/guilds/%s/channels' % self.gid) or []
        sec = find_section(chans, COMMUNITY_SECTION)
        if not sec:
            return
        general = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) in ('general', 'general-chat')), None)
        xp, last = self.state['xp'], self.state['chan_last']
        ups = []
        for c in chans:
            if c.get('type') != 0 or c.get('parent_id') != sec['id']:
                continue
            after = last.get(c['id'])
            if after is None:                                # first time: start from now
                newest = self.main('GET', '/channels/%s/messages?limit=1' % c['id']) or []
                last[c['id']] = newest[0]['id'] if newest else '0'
                continue
            msgs = sorted(self.main('GET', '/channels/%s/messages?after=%s&limit=100' % (c['id'], after)) or [], key=lambda m: int(m['id']))
            for m in msgs:
                last[c['id']] = m['id']
                a = m.get('author') or {}
                if a.get('bot') or m.get('webhook_id') or m.get('type') not in (0, 19):
                    continue
                e = xp.setdefault(a['id'], {'xp': 0, 't': 0, 'lvl': 0})
                t = snow_ms(m['id']) / 1000
                if t - e['t'] < XP_GAP:
                    continue
                e['t'] = t
                e['xp'] += 1
                lv = level_for(e['xp'])
                if lv and lv[0] > e['lvl']:
                    e['lvl'] = lv[0]
                    ups.append((a['id'], a.get('global_name') or a.get('username'), lv))
        for uid, name, (need, role_name, color) in ups:
            try:
                self.give_level(uid, role_name, color)
            except RuntimeError as err:
                self.log('level role not given: %s' % str(err)[:100])
            if general:
                self.main('POST', '/channels/%s/messages' % general['id'], {
                    'content': '🎉 <@%s> just reached **%s** (%d messages)! Thanks for being part of Odds & Ends.' % (uid, role_name, need),
                    'allowed_mentions': {'users': [uid]}})

    def give_level(self, uid, role_name, color, ladder=None):
        roles = self.main('GET', '/guilds/%s/roles' % self.gid) or []
        by = {r['name']: r for r in roles}
        if role_name not in by:
            by[role_name] = self.main('POST', '/guilds/%s/roles' % self.gid, {'name': role_name, 'color': color, 'hoist': False, 'mentionable': False})
        self.main('PUT', '/guilds/%s/members/%s/roles/%s' % (self.gid, uid, by[role_name]['id']))
        for _, other, _ in ladder or LEVELS:                     # keep only the highest role of this ladder
            if other != role_name and other in by:
                try:
                    self.main('DELETE', '/guilds/%s/members/%s/roles/%s' % (self.gid, uid, by[other]['id']))
                except RuntimeError:
                    pass

    def invites(self):
        try:
            invs = self.main('GET', '/guilds/%s/invites' % self.gid) or []
        except RuntimeError as e:
            self.log('invites unreadable: %s' % str(e)[:100])
            return
        now = {i['code']: (i.get('uses') or 0, (i.get('inviter') or {}).get('id'), (i.get('inviter') or {}).get('bot'),
                           (i.get('inviter') or {}).get('global_name') or (i.get('inviter') or {}).get('username'))
               for i in invs}
        old = self.state.get('invites')
        self.state['invites'] = {c: v[0] for c, v in now.items()}
        if old is None:
            return                                           # first run: start counting from now
        rec, lines, ups = self.state['recruits'], [], []
        for code, (uses, uid, bot, name) in now.items():
            inc = uses - old.get(code, 0)
            if inc <= 0 or not uid or bot or uid == self.owner:
                continue
            before = rec.get(uid, 0)
            rec[uid] = before + inc
            lines.append('🔗 %s\'s invite brought in %d new member%s (%d total)' % (name, inc, '' if inc == 1 else 's', rec[uid]))
            old_lv, new_lv = level_for(before, RECRUIT), level_for(rec[uid], RECRUIT)
            if new_lv and new_lv != old_lv:
                ups.append((uid, new_lv))
        self.say_modlog(lines)
        chans = (self.main('GET', '/guilds/%s/channels' % self.gid) or []) if ups else []
        general = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) in ('general', 'general-chat')), None)
        for uid, (need, role_name, color) in ups:
            try:
                self.give_level(uid, role_name, color, RECRUIT)
            except RuntimeError as err:
                self.log('recruit role not given: %s' % str(err)[:100])
            if general:
                self.main('POST', '/channels/%s/messages' % general['id'], {
                    'content': '🔗 <@%s> is now a **%s**: %d people joined through their invite. Thank you for growing Odds & Ends!' % (uid, role_name, need),
                    'allowed_mentions': {'users': [uid]}})

    def weekly_card(self):
        now = dt.datetime.fromtimestamp(self.clock(), CT)
        week = '%d-W%02d' % now.isocalendar()[:2]
        if now.weekday() != 6 or now.hour < 18 or self.state.get('card_week') == week or not self.whisk_ch:
            return
        import record as R
        kalshi = []                                            # Kalshi was removed from the server (owner, Dec 20)
        try:
            meme = R.meme_rows(R.get(R.MEME_LEDGER))
        except (urllib.error.URLError, OSError):
            meme = []
        live_k, cur_m, _ = R.split(kalshi, meme)
        card = week_card(live_k, cur_m, now, sum(1 for _ in (self.state.get('members') or {})))
        self.state['card_week'] = week
        if not card:
            return
        text, html_page = card
        import cardkit
        png = cardkit.render(html_page, name='week.png')
        body = {'content': '📸 **This week\'s share card** is ready. Long-press the picture to save it, then post it with this caption:\n\n' + text,
                'allowed_mentions': {'parse': []}}
        if png and hasattr(self.whisk, 'upload'):
            body['embeds'] = [{'image': {'url': 'attachment://week.png'}, 'color': 0xD4A017}]
            self.whisk.upload('/channels/%s/messages' % self.whisk_ch['id'], body, [('week.png', png)])
        else:
            self.whisk('POST', '/channels/%s/messages' % self.whisk_ch['id'], body)
        self.log('weekly share card posted')

    def poll(self):
        now = dt.datetime.fromtimestamp(self.clock(), CT)
        week = '%d-W%02d' % now.isocalendar()[:2]
        if now.weekday() != 0 or now.hour < 10 or self.state.get('poll_week') == week:
            return
        chans = self.main('GET', '/guilds/%s/channels' % self.gid) or []
        sug = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == 'suggestions'), None)
        if not sug:
            return
        prev = self.state.get('poll_msg')
        if prev and self.whisk_ch:
            try:
                p = (self.main('GET', '/channels/%s/messages/%s' % (sug['id'], prev)) or {}).get('poll') or {}
                counts = {c['id']: c.get('count', 0) for c in (p.get('results') or {}).get('answer_counts') or []}
                answers = [(counts.get(a['answer_id'], 0), a['poll_media'].get('text')) for a in p.get('answers') or []]
                if answers and max(answers)[0] > 0:
                    top = max(answers)
                    self.whisk('POST', '/channels/%s/messages' % self.whisk_ch['id'], {
                        'content': '🗳️ Members voted on what to build next: **%s** won with %d vote%s (%s).' % (
                            top[1], top[0], '' if top[0] == 1 else 's', ', '.join('%s %d' % (t, n) for n, t in sorted(answers, reverse=True))),
                        'allowed_mentions': {'parse': []}})
            except RuntimeError:
                pass
        msg = self.main('POST', '/channels/%s/messages' % sug['id'], {
            'poll': {'question': {'text': '🛠️ What should Odds & Ends build next?'},
                     'answers': [{'poll_media': {'text': t, 'emoji': {'name': e}}} for e, t in IDEAS],
                     'duration': 168, 'allow_multiselect': True},
            'allowed_mentions': {'parse': []}})
        self.state['poll_week'], self.state['poll_msg'] = week, msg.get('id')
        self.log('weekly poll posted')


def week_card(kalshi, meme, now, members=0):
    """(caption, card html) for the week ending `now`, or None when nothing settled this week."""
    import cardkit
    import record as R
    since = (now - dt.timedelta(days=7)).astimezone(dt.timezone.utc).isoformat()
    week = [r for r in kalshi + meme if r['result'] in ('won', 'lost') and r['pnl'] is not None and (r['closed'] or r['at']) >= since]
    if not week:
        return None
    k = R.stats([r for r in week if r['src'] == 'kalshi'])
    m = R.stats([r for r in week if r['src'] == 'meme'])
    best = max(week, key=lambda r: r['pnl'])
    total = round(k['pnl'] + m['pnl'], 2)
    tiles = [('MEME SIGNALS', '%d–%d' % (m['wins'], m['losses']), ''),
             ('WEEK ON PAPER', R.money(total), 'up' if total >= 0 else 'down')]
    head = 'Best call: %s' % best['what'][:28]
    line = '%s on a $10 paper pick. Every result tracked.' % R.money(best['pnl'])
    page = cardkit.standard('WEEKLY', 'WEEK OF %s' % (now - dt.timedelta(days=6)).strftime('%b %d').upper(), head, line, tiles,
                            pill='RESULTS', foot_left='Odds & Ends · paper-tracked · not advice')
    caption = ('This week at WHISK3Y Intelligence: meme signals %d–%d, %s on $10 paper trades. Best call: %s (%s). '
               'Solana and Pump.fun research around the clock. Paper-tracked, not advice.%s' % (
                   m['wins'], m['losses'], R.money(total), best['what'], R.money(best['pnl']),
                   ' Join %d members.' % members if members else ''))
    return caption, page
