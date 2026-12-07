"""🛡️ Protection: Discord's own AutoMod rules for Odds & Ends, set up by the bot (Server change workflow, action=protect).

Discord runs these rules itself, instantly, for free: a blocked message never appears, and an alert lands in the private
#mod-log. Rules (each made once, found again by name, so running twice changes nothing):
  * 🛡️ Scams: fake Nitro/Steam gifts, "connect your wallet", seed phrases, fake airdrops, invites to other servers.
    A crypto-and-money server is a scam magnet; blocked + alert + 10-minute timeout.
  * 🛡️ Spam: Discord's spam detector. Blocked + alert.
  * 🛡️ Mention raids: 5+ mentions in one message. Blocked + alert + 10-minute timeout, plus Discord's raid protection.
  * 🛡️ Slurs and sexual content: Discord's word lists (ordinary swearing is allowed). Blocked + alert.
Channels only the bots post in are left out (members can't write there anyway), so scanner alerts are never touched.
The owner and admins are never blocked (Discord exempts them). Needs the bot's Manage Server permission.
"""
SEND = 1 << 11
ALERT_CHANNEL = 'mod-log'
TIMEOUT = 600
SCAM_WORDS = ['*free nitro*', '*nitro for free*', '*steam gift*', '*gift nitro*', '*claim your nitro*',
              '*connect your wallet*', '*connect wallet*', '*wallet connect*', '*seed phrase*', '*recovery phrase*',
              '*private key*', '*claim airdrop*', '*claim your airdrop*', '*airdrop is live*', '*free airdrop*',
              '*double your crypto*', '*send me your*', '*dm me to earn*', '*guaranteed profit*', '*investment manager*']
SCAM_REGEX = [r'(discord\.gg|discord(app)?\.com/invite)/[a-z0-9-]+',     # invites to other servers
              r'(dlscord|discorcl|disc0rd|steamcommunlty|steamcomnunity)\.\w+']   # look-alike scam domains


def rules(alert_id, exempt):
    block = {'type': 1, 'metadata': {'custom_message': 'Blocked by Odds & Ends protection. If this was a mistake, ask in #💡┃suggestions.'}}
    alert = {'type': 2, 'metadata': {'channel_id': alert_id}}
    timeout = {'type': 3, 'metadata': {'duration_seconds': TIMEOUT}}
    common = {'event_type': 1, 'enabled': True, 'exempt_channels': exempt[:50], 'exempt_roles': []}
    return [
        dict(common, name='🛡️ Scams', trigger_type=1,
             trigger_metadata={'keyword_filter': SCAM_WORDS, 'regex_patterns': SCAM_REGEX}, actions=[block, alert, timeout]),
        dict(common, name='🛡️ Spam', trigger_type=3, trigger_metadata={}, actions=[block, alert]),
        dict(common, name='🛡️ Mention raids', trigger_type=5,
             trigger_metadata={'mention_total_limit': 5, 'mention_raid_protection_enabled': True}, actions=[block, alert, timeout]),
        dict(common, name='🛡️ Slurs and sexual content', trigger_type=4,
             trigger_metadata={'presets': [2, 3]}, actions=[block, alert]),
    ]


def bot_only(chans, gid):
    """Text channels where @everyone can't send (scanner and board channels)."""
    out = []
    for c in chans:
        if c.get('type') not in (0, 5):
            continue
        ow = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == gid), None)
        if ow and int(ow.get('deny') or 0) & SEND:
            out.append(c['id'])
    return out


def plan(existing, wanted):
    """[(verb, rule)]: create when no rule of that name exists; one rule per Discord-limited trigger type."""
    names = {r.get('name') for r in existing}
    single = {r.get('trigger_type') for r in existing if r.get('trigger_type') in (3, 4, 5)}   # Discord allows one each
    steps = []
    for r in wanted:
        if r['name'] in names:
            steps.append(('keep', r))
        elif r['trigger_type'] in single:
            steps.append(('skip', r))           # an older rule of this kind exists (made by hand): left as it is
        else:
            steps.append(('create', r))
    return steps


def run(api, gid, chans, mode, norm):
    alert = next((c for c in chans if c.get('type') == 0 and norm(c['name']) == ALERT_CHANNEL), None)
    if not alert:
        print('Stopped: no #mod-log channel for the alerts. Nothing was changed.')
        return 1
    existing = api('GET', '/guilds/%s/auto-moderation/rules' % gid) or []
    steps = plan(existing, rules(alert['id'], bot_only(chans, gid)))
    print('Plan (alerts go to #%s; %d bot-only channels left out):' % (alert['name'], len(bot_only(chans, gid))))
    for verb, r in steps:
        print('  %-6s %s' % (verb, r['name']) + ('  (a rule of this kind already exists)' if verb == 'skip' else ''))
    if mode != 'apply':
        print('\nPlan only. Run again with mode = apply to do it.')
        return 0
    for verb, r in steps:
        if verb == 'create':
            api('POST', '/guilds/%s/auto-moderation/rules' % gid, r)
            print('Done: created', r['name'])
    return 0
