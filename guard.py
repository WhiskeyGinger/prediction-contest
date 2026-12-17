"""🛡️ Guard: anti-nuke, raid lockdown, new-account gate, alt flags and the welcome drip (added 2026-12-17).

Runs inside the community kit (community.py) in the 🥃 Whisk3y bot's loop, so it checks about every 2 minutes while the
bot is on (each run stays on ~13.5 of every 15 minutes). Uses the Odds & Ends bot for server actions and the Whisk3y bot
for DMs. GUARD=off (repo variable) turns every action off; the checks then only report in #mod-log.

  * 🧨 Anti-nuke: anyone other than the owner, our bots and GUARD_TRUSTED (comma-separated user ids) who deletes 3+
    channels or roles, bans/kicks 4+ members, or creates 3+ webhooks within 10 minutes has all their roles removed
    (a bot is kicked) and the webhooks they made are deleted. The owner is pinged in 🥃┃whisk3y. A bot added by
    anyone but the owner is reported at once.
  * 🚨 Raid lockdown: 8+ joins in 10 minutes, at least half of them accounts under 7 days old, pauses invites and
    member DMs for 1 hour (Discord's own raid tool; it lifts by itself) and gates every joiner of the burst.
  * 🌱 New-account gate: an account under 7 days old gets the 🌱 Newcomer role for its first 24 hours. Newcomers can
    read 💬 COMMUNITY but not post there (they can still ask in #ask-whisk3y and open a ticket). Removed automatically.
  * 🚩 Alt flags: each join gets a score in #mod-log (new account, no avatar, auto-style name, joined in a burst).
  * 👋 Welcome drip: three short DMs from Whisk3y to each new member (about 1 hour, 3 days and 7 days after joining).
    Members type "no dms" in #ask-whisk3y to stop them ("dms on" to restart).
"""
import datetime as dt
import re

MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
WINDOW = 10 * MIN
NUKE = {'deletes': ({12, 32}, 3, 'deleted %d channels/roles'), 'removals': ({20, 22}, 4, 'kicked/banned %d members'),
        'webhooks': ({50}, 3, 'created %d webhooks')}
BOT_ADD, MEMBER_PRUNE = 28, 21
RAID_JOINS, NEW_DAYS, LOCK = 8, 7, HOUR
NEWCOMER = ('🌱 Newcomer', 0x95A5A6)
GATE_HOURS = 24
# Send Messages, Embed Links, Attach Files, Create Public Threads, Send Messages in Threads
GATE_DENY = (1 << 11) | (1 << 14) | (1 << 15) | (1 << 35) | (1 << 38)
GATE_SKIP = {'ask-whisk3y', 'support'}
AUTO_NAME = re.compile(r'^[a-z]+[._]?[a-z]*\d{4,}$', re.I)
DRIP = [(HOUR,
         '👋 Welcome to **Odds & Ends**! Quick start:\n• Open **📌 START HERE** and pick what you want to see in the join menu.\n'
         '• Ask me anything in **#ask-whisk3y**, like "what is a Kalshi pick?"\n• Need help? Write in **#support** for a private ticket.'),
        (3 * DAY,
         '👀 Tip from Whisk3y: type `follow NVDA`, `follow Steelers` or `follow $PEPE` in **#ask-whisk3y** and I\'ll DM you '
         'when it shows up in an alert. Tap 🎯 under a pick to join the free paper league in **#league**.'),
        (7 * DAY,
         '🏆 One week in! Every Sunday there\'s a new beginner lesson in **#learn**, and on Mondays you can vote on what we build '
         'next in **#suggestions**. Bring friends with your invite link to earn 🥉 Recruiter and up.')]
DRIP_PER_TICK = 10
NO_DMS = re.compile(r'^\s*(no|stop)\s+dms?\s*$', re.I)
DMS_ON = re.compile(r'^\s*dms?\s+on\s*$', re.I)


def blank():
    return {'acts': [], 'joins': [], 'newcomers': {}, 'drip': {}, 'nodm': [], 'raid_until': 0, 'handled': {}, 'gated': False}


def alt_score(user, join_ms, account_days, in_burst):
    why = []
    if account_days < NEW_DAYS:
        why.append('new account')
    if not user.get('avatar'):
        why.append('no avatar')
    if AUTO_NAME.match(user.get('username') or ''):
        why.append('auto-style name')
    if in_burst:
        why.append('joined in a burst')
    return len(why) + (1 if account_days < 1 else 0), why


def nuke_trips(acts, now_ms):
    """{actor: [reason]} for actors over a limit in the last WINDOW. acts: [{'u','t','a','target'}]."""
    out = {}
    recent = [a for a in acts if now_ms - a['t'] <= WINDOW]
    for actor in {a['u'] for a in recent}:
        mine = [a for a in recent if a['u'] == actor]
        for kinds, limit, text in NUKE.values():
            n = sum(1 for a in mine if a['a'] in kinds)
            if n >= limit:
                out.setdefault(actor, []).append(text % n)
        if any(a['a'] == MEMBER_PRUNE for a in mine):
            out.setdefault(actor, []).append('pruned members')
    return out


def raid(joins, now_ms):
    recent = [j for j in joins if now_ms - j['t'] <= WINDOW]
    young = sum(1 for j in recent if j['days'] < NEW_DAYS)
    return len(recent) >= RAID_JOINS and young * 2 >= len(recent), recent


class Guard:
    def __init__(self, community, env=None):
        self.c = community
        env = env or {}
        self.on = (env.get('GUARD') or 'on').lower() != 'off'
        self.trusted = {x.strip() for x in (env.get('GUARD_TRUSTED') or '').split(',') if x.strip()}
        self.role_id = None

    @property
    def s(self):
        g = self.c.state.setdefault('guard', blank())
        for k, v in blank().items():
            g.setdefault(k, v)
        return g

    def trusted_ids(self):
        return {self.c.owner, self.c.me, self.c.main_id()} | self.trusted

    def alert(self, text):
        self.c.say_modlog([text])
        if self.c.whisk_ch:
            try:
                self.c.whisk('POST', '/channels/%s/messages' % self.c.whisk_ch['id'],
                             {'content': ('<@%s> ' % self.c.owner if self.c.owner else '') + text[:1800],
                              'allowed_mentions': {'users': [self.c.owner] if self.c.owner else []}})
            except RuntimeError:
                pass

    # --- 🧨 anti-nuke ------------------------------------------------------------------------------------------------
    def on_audit(self, entries, users):
        now = self.c.clock() * 1000
        trusted = self.trusted_ids()
        for e in entries:
            u, a = e.get('user_id'), e.get('action_type')
            if not u or u in trusted:
                continue
            if a == BOT_ADD:
                self.alert('🤖 **A bot was added by %s**, not by you. If you didn\'t expect this, remove it (Server Settings > '
                           'Integrations).' % users.get(u, 'someone'))
            if any(a in k for k, _, _ in NUKE.values()) or a in (BOT_ADD, MEMBER_PRUNE):
                self.s['acts'].append({'u': u, 't': now, 'a': a, 'target': e.get('target_id')})
        self.s['acts'] = [x for x in self.s['acts'] if now - x['t'] <= WINDOW]
        for actor, why in nuke_trips(self.s['acts'], now).items():
            if now - self.s['handled'].get(actor, 0) < HOUR:
                continue
            self.s['handled'][actor] = now
            self.contain(actor, users.get(actor, actor), why)
        self.s['handled'] = {k: v for k, v in self.s['handled'].items() if now - v < DAY}

    def contain(self, actor, name, why):
        done = []
        if self.on:
            gid = self.c.gid
            try:
                m = self.c.main('GET', '/guilds/%s/members/%s' % (gid, actor))
                if (m.get('user') or {}).get('bot'):
                    self.c.main('DELETE', '/guilds/%s/members/%s' % (gid, actor))
                    done.append('kicked the bot')
                else:
                    self.c.main('PATCH', '/guilds/%s/members/%s' % (gid, actor), {'roles': []})
                    done.append('removed all their roles')
            except RuntimeError as e:
                done.append("couldn't remove their access (%s: their role may be above the bot's)" % str(e)[:60])
            for x in self.s['acts']:
                if x['u'] == actor and x['a'] == 50 and x.get('target'):
                    try:
                        self.c.main('DELETE', '/webhooks/%s' % x['target'])
                        done.append('deleted a webhook they made')
                    except RuntimeError:
                        pass
        self.alert('🧨 **Possible nuke by %s:** %s. %s. Check #mod-log; restore from the backup if anything is gone.'
                   % (name, ', '.join(why), ('I ' + ', '.join(done)) if done else 'Guard actions are off (GUARD=off)'))

    # --- 🚨 raids, 🌱 gate, 🚩 alt flags, 👋 drip start -------------------------------------------------------------------
    def on_joins(self, joins, now_ms, days_of):
        """joins: member objects of people who just joined. Returns extra #mod-log lines."""
        if not joins:
            return []
        for m in joins:
            self.s['joins'].append({'id': m['user']['id'], 't': now_ms, 'days': days_of(m['user']['id'])})
        self.s['joins'] = [j for j in self.s['joins'] if now_ms - j['t'] <= WINDOW]
        is_raid, burst = raid(self.s['joins'], now_ms)
        lines = []
        if is_raid and now_ms >= self.s['raid_until']:
            self.lockdown(len(burst), now_ms)
        raiding = now_ms < self.s['raid_until'] + WINDOW
        burst_ids = {j['id'] for j in burst} if is_raid else set()
        for m in joins:
            u = m['user']
            days = days_of(u['id'])
            score, why = alt_score(u, now_ms, days, u['id'] in burst_ids)
            if score >= 3:
                lines.append('🚩 **%s** looks like an alt or throwaway: %s' % (u.get('global_name') or u.get('username'), ', '.join(why)))
            if days < NEW_DAYS or raiding:
                self.gate(u['id'], now_ms)
            if u['id'] not in self.s['nodm']:
                self.s['drip'][u['id']] = {'j': now_ms, 'n': 0}
        return lines

    def lockdown(self, n, now_ms):
        until = now_ms + LOCK
        self.s['raid_until'] = until
        stamp = dt.datetime.fromtimestamp(until / 1000, dt.timezone.utc).isoformat()
        ok = False
        if self.on:
            try:
                self.c.main('PUT', '/guilds/%s/incident-actions' % self.c.gid,
                            {'invites_disabled_until': stamp, 'dms_disabled_until': stamp})
                ok = True
            except RuntimeError as e:
                self.c.log('lockdown failed: %s' % str(e)[:100])
        self.alert('🚨 **Raid alert:** %d joins in 10 minutes, mostly brand-new accounts. %s Every joiner of the burst is '
                   'gated as 🌱 Newcomer.' % (n, 'Invites and member DMs are paused for 1 hour (lifts by itself).' if ok else
                                              "I couldn't pause invites (needs Manage Server, or GUARD=off)."))

    def newcomer_role(self):
        if self.role_id:
            return self.role_id
        roles = self.c.main('GET', '/guilds/%s/roles' % self.c.gid) or []
        r = next((r for r in roles if r['name'] == NEWCOMER[0]), None)
        if not r:
            r = self.c.main('POST', '/guilds/%s/roles' % self.c.gid, {'name': NEWCOMER[0], 'color': NEWCOMER[1], 'hoist': False,
                                                                      'mentionable': False, 'permissions': '0'})
        self.role_id = r['id']
        return self.role_id

    def ensure_gate(self, chans):
        """Newcomers can't post in 💬 COMMUNITY (except #ask-whisk3y). Only adds a missing overwrite."""
        from community import COMMUNITY_SECTION
        from health import norm_channel
        rid = self.newcomer_role()
        sec = next((c for c in chans if c.get('type') == 4 and c['name'] == COMMUNITY_SECTION), None)
        if not sec:
            return 0
        n = 0
        for c in chans:
            if c.get('parent_id') != sec['id'] or c.get('type') not in (0, 5, 15) or norm_channel(c['name']) in GATE_SKIP:
                continue
            ow = next((o for o in c.get('permission_overwrites') or [] if o['id'] == rid), None)
            if ow and int(ow['deny']) & GATE_DENY == GATE_DENY:
                continue
            self.c.main('PUT', '/channels/%s/permissions/%s' % (c['id'], rid), {'type': 0, 'allow': '0', 'deny': str(GATE_DENY)})
            n += 1
        return n

    def gate(self, uid, now_ms):
        if not self.on:
            return
        try:
            self.c.main('PUT', '/guilds/%s/members/%s/roles/%s' % (self.c.gid, uid, self.newcomer_role()))
            self.s['newcomers'][uid] = now_ms + GATE_HOURS * HOUR
        except RuntimeError as e:
            self.c.log('newcomer role not given: %s' % str(e)[:100])

    # --- every 2 minutes ---------------------------------------------------------------------------------------------
    def tick(self):
        now = self.c.clock() * 1000
        if self.on and not self.s['gated']:
            try:
                self.ensure_gate(self.c.main('GET', '/guilds/%s/channels' % self.c.gid) or [])
                self.s['gated'] = True
            except RuntimeError as e:
                self.c.log('newcomer gate not set up yet: %s' % str(e)[:100])
        for uid, until in list(self.s['newcomers'].items()):
            if now >= until:
                try:
                    self.c.main('DELETE', '/guilds/%s/members/%s/roles/%s' % (self.c.gid, uid, self.newcomer_role()))
                except RuntimeError:
                    pass                                     # left the server, or the role is already gone
                del self.s['newcomers'][uid]
        self.drip(now)

    def drip(self, now):
        members = self.c.state.get('members') or {}
        sent = 0
        for uid, d in list(self.s['drip'].items()):
            if uid in self.s['nodm'] or (members and uid not in members) or d['n'] >= len(DRIP):
                del self.s['drip'][uid]
                continue
            due = [i for i in range(d['n'], len(DRIP)) if now - d['j'] >= DRIP[i][0]]
            if not due or sent >= DRIP_PER_TICK:
                continue
            text = DRIP[due[-1]][1]                          # bot was off for days: send only the latest tip
            sent += 1
            d['n'] = due[-1] + 1
            try:
                ch = self.c.whisk('POST', '/users/@me/channels', {'recipient_id': uid})
                self.c.whisk('POST', '/channels/%s/messages' % ch['id'], {
                    'content': text + '\n\n-# Reply "no dms" in #ask-whisk3y to stop these tips.', 'allowed_mentions': {'parse': []}})
            except RuntimeError as e:
                if '50007' in str(e) or '403' in str(e):
                    del self.s['drip'][uid]                  # DMs closed: stop trying
                self.c.log('welcome DM not sent: %s' % str(e)[:80])

    def command(self, uid, q):
        if NO_DMS.match(q):
            if uid not in self.s['nodm']:
                self.s['nodm'].append(uid)
            self.s['drip'].pop(uid, None)
            return '🔕 Got it, no more tip DMs from me. (Watchlist alerts you asked for still come.) Type `dms on` to undo.'
        if DMS_ON.match(q):
            self.s['nodm'] = [x for x in self.s['nodm'] if x != uid]
            return '🔔 Tip DMs are back on.'
        return None
