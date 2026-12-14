"""📌 Strategy cards for the 🧪 TEST LAB channels (Server change workflow, action lab-pins).

Each test-lab channel gets one pinned "Strategy card": what is being tested there, its rules in plain English, and how it is
judged. mode=plan lists every channel in 🧪 TEST LAB with its topic, its latest posts and whether a card is written for it;
mode=apply posts each card and pins it, or edits the card already pinned (found by its footer MARK), so it's safe to rerun.
Cards live in CARDS below, keyed by the channel's name without its emoji ('grads-plus-shoen').
"""
from health import norm_channel
from layout import LAB

MARK = 'Strategy card'
CARDS = {
    'strategy-testing-lab': {
        'title': 'Meme radar · the main paper strategies',
        'what': 'Private feed of every 🐸 Radar and 🎓 Graduates paper trade (the members only see Graduates), plus the pinned 🧪 All tests board.',
        'fields': [
            ('🐸 Radar · buy', 'Solana meme coins with **$40K+ liquidity** (or $60K+ market cap still on the Pump.fun curve) that score **70+/100** '
                              'on momentum, buyers and safety. **85+** with every safety check passed = 🔴 TOP SIGNAL.'),
            ('🎓 Graduates · buy', 'Coins that **just left Pump.fun**, judged 6–45 min after graduating: $10K+ liquidity, 20+ buyers in 15 min, '
                                  'score **60+**, and every safety check passes: mint and freeze revoked, creator holds under 5%, top 10 wallets '
                                  'hold 30% or less, no insider wallets, no RugCheck danger. Checked again right before buying.'),
            ('Sell (both, v2)', '🎯 **+50%** take profit · 🛑 **−30%** stop loss · ⏰ **24 h** limit, whichever comes first. Bought right after the '
                                '🟢 BUY post and sold right after the 🔴 SELL post, with fees and slippage (1.5–3%) taken off.'),
            ('🧪 Strategy lab (silent)', 'The same coins re-run with other sell rules side by side: bigger target (+100%), quick (+30/−20%), '
                                        'tight stop (−15%), fast (1 h), wide stop (−50%), wait-10-min-confirm, half-hour and small win (+20/−20%, 1 h). '
                                        'Results are on the pinned board.'),
            ('How it\'s judged', '**Average return per trade** over many trades. Overnight (11 PM–7 AM) it trades silently, without posts.'),
        ]},
    'grads-plus-shoen': {
        'title': '🥃 Grads + Shoen · Graduates with Shoen\'s copycat rules',
        'what': 'The 🎓 Graduates strategy, but it skips **copycat coins** ("vamps"), the main rule in Shoen\'s video *How I Find Which Memecoins To Buy*.',
        'fields': [
            ('Buy', 'Every Graduates buy, but only if it\'s an **original**: DexScreener\'s search finds no older coin with the same ticker or name that\'s at '
                    'least as big (that would make this one the vamp), and fewer than 2 same-name rivals at a quarter of its size or more (a PvP). '
                    'If the search fails, it doesn\'t buy.'),
            ('📌 Pinned traders (label only)', 'Each trade notes whether Shoen, Trey, Cupsey or kryptokingg holds the coin or was seen buying it. '
                                              'Not a rule yet: the scoreboard shows if it helps.'),
            ('Sell', 'Exactly like Graduates: 🎯 +50% · 🛑 −30% · ⏰ 24 h. Same fill and sale as the Graduates trade.'),
            ('How it\'s judged', 'Head to head with all Graduates on the same dates (average return per trade), and how the skipped copycats did. '
                                 'Started Dec 8 · give it 2–3 weeks.'),
        ]},
    'bot-dry-run': {
        'title': '🤖 Bot dry run · what a real buy bot would have got',
        'what': 'On every meme radar 🟢 BUY and 🔴 SELL, it asks Jupiter (Solana\'s swap service) what a real $10 trade would actually fill at.',
        'fields': [
            ('How', 'Quotes $10 of USDC into the coin the moment it passes its checks (before the post, as a bot would), and quotes selling those '
                    'tokens back the moment the sell rule hits. 3% slippage limit, about $0.01 network fee per transaction.'),
            ('Why', 'The paper trades use the chart price. This shows the **real cost**: price impact, fees, and how much a few seconds of speed is worth.'),
            ('Safe', 'Read-only price quotes: no wallet, no key, nothing is ever bought. Real results would be a bit worse (bots front-running).'),
        ]},
    'resting-orders': {
        'title': '🪤 Resting orders (Kalshi maker test, v2)',
        'what': 'Instead of paying Kalshi\'s asking price, it places a buy order on the **favorite** (the side Kalshi prices at 50¢+) **2¢ under '
                'Pinnacle\'s fair price** (after Kalshi\'s smaller maker fee) and waits for someone to sell to it.',
        'fields': [
            ('Rules', 'Game winners **and** spreads & totals · order price 10–90¢ · up to 20 orders of each per scan. Counts as bought only if Kalshi '
                      'trades through its price before the game starts; an order that never fills costs nothing.'),
            ('Why', 'In the backtest, resting orders on favorites made +9% while underdogs lost 12%. Favorites only since Dec 2.'),
            ('How it\'s judged', '**Closing price check** (did the price move our way by game time?) and the fill rate. The catch: orders tend to fill '
                                 'when news goes against you.'),
        ]},
    'favorite-orders': {
        'title': '⭐ Favorite orders · ⚪ RETIRED Dec 2',
        'what': 'Resting buy order on the **big favorite only** (75–95% to win per Pinnacle), 1¢ under Pinnacle\'s fair price after the maker fee.',
        'fields': [
            ('Rules', 'One order per game, 75–95¢. Counted as bought only if Kalshi traded through the price before the start. No odds credits.'),
            ('Status', 'No new trades. The idea now lives inside 🪤 Resting orders (favorites, 10–90¢). This channel keeps its final record.'),
        ]},
    'smart-bar': {
        'title': '🎯 Smart bar · ⚪ RETIRED Dec 2',
        'what': 'Like the live game picks, but the fair price came from three sharp sources: **Pinnacle 55% + the Betfair and Matchbook exchanges 45%**.',
        'fields': [
            ('Rules', 'A moving bar: 0.5¢ + 1.5 × how much the sharp books disagreed (0.5–8¢). Games priced 10–90¢, bought at Kalshi\'s price plus the fee.'),
            ('Status', 'No new trades. This channel keeps its final record.'),
        ]},
    'line-move-watcher': {
        'title': '⚡ Line-move watcher · ⚪ RETIRED Dec 2',
        'what': 'Watched for Pinnacle\'s odds **jumping 3+ points within about 3 hours** (injuries, lineups, sharp money) and bought the side Pinnacle '
                'moved toward if Kalshi hadn\'t caught up.',
        'fields': [
            ('Rules', 'Needed a gap of 2¢+ after the fee, games priced 10–90¢, at most 75 odds credits a day.'),
            ('Status', 'No new trades. This channel keeps its final record.'),
        ]},
    'the--leaderboard': {
        'title': '🏆 Practice leaderboard · how it ranks',
        'what': 'One board ranking every Kalshi practice test against the live formula, plus a separate 🐸 meme radar section.',
        'fields': [
            ('Kalshi tests', 'Ranked by the **closing price check**: the price at game time minus the price paid. Consistently positive = a real edge. '
                             'Win/loss records come second until hundreds of trades have settled. Only trades that actually bought count.'),
            ('Meme radar', 'Ranked on its own by **average return per trade** (meme coins have no closing price), never mixed with Kalshi.'),
            ('Promotion', 'When a test meets its bar, the main scan posts ✅ Practice version ready for review, and Claude reviews the data before proposing a switch.'),
        ]},
    'weekly-pick-ems': {
        'title': '🏈 Your weekly NFL pick\'em sheet · how picks are made',
        'what': 'Straight-up picks for your pick\'em pool with friends: one sheet each week, edited in place as odds move.',
        'fields': [
            ('Picks', 'The team the sharpest available odds favor: **Pinnacle**, then the betting exchanges, then the sportsbook consensus, blended 50/50 '
                      'with Kalshi\'s price. Tiebreaker: the Monday night total points.'),
            ('Updates', '🔄 Pick change alert when a favorite flips before kickoff; 🏁 results each week with the season record.'),
            ('Cost', 'Uses odds the main scan already stores: no extra Odds API credits.'),
        ]},
}


def lab_channels(chans):
    cat = next((c for c in chans if c.get('type') == 4 and c.get('name') == LAB), None)
    if not cat: return None
    return sorted((c for c in chans if c.get('type') == 0 and c.get('parent_id') == cat['id']), key=lambda c: c.get('position', 0))


def embed(key, card):
    return {'title': '📌 %s' % card['title'], 'color': 0xE0962B, 'description': card['what'],
            'fields': [{'name': n, 'value': v[:1024], 'inline': False} for n, v in card['fields']],
            'footer': {'text': '%s · %s · paper only, not advice' % (MARK, key)}}


def pinned_card(api, ch):
    for m in api('GET', '/channels/%s/pins' % ch['id']) or []:
        if any(MARK in ((e.get('footer') or {}).get('text') or '') for e in m.get('embeds') or []): return m
    return None


def run(api, gid, chans, mode, show=print):
    lab = lab_channels(chans)
    if lab is None:
        show('No %s category found. Nothing changed.' % LAB); return 1
    show('%d channels in %s:' % (len(lab), LAB))
    todo = []
    for c in lab:
        key = norm_channel(c['name']); card = CARDS.get(key)
        show('\n#%s  [%s]  topic: %s' % (c['name'], 'card ready' if card else 'NO CARD', (c.get('topic') or '—')[:200]))
        if mode != 'apply':
            try:
                for m in (api('GET', '/channels/%s/messages?limit=4' % c['id']) or [])[:4]:
                    who = (m.get('author') or {}).get('username', '?')
                    t = '; '.join((e.get('title') or (e.get('description') or '')[:80]) for e in m.get('embeds') or []) or (m.get('content') or '')[:100]
                    show('    · %s %s: %s' % (m.get('timestamp', '')[:16], who, t[:160]))
            except RuntimeError as e:
                show('    (could not read messages: %s)' % e)
        if card: todo.append((c, key, card))
    if mode != 'apply':
        show('\nPlan only: %d cards would be posted or updated. Run again with mode = apply.' % len(todo)); return 0
    for c, key, card in todo:
        body = {'embeds': [embed(key, card)], 'allowed_mentions': {'parse': []}}
        old = pinned_card(api, c)
        if old:
            api('PATCH', '/channels/%s/messages/%s' % (c['id'], old['id']), body); show('#%s: card updated' % c['name']); continue
        m = api('POST', '/channels/%s/messages' % c['id'], body)
        try: api('PUT', '/channels/%s/pins/%s' % (c['id'], m['id'])); show('#%s: card posted and pinned' % c['name'])
        except RuntimeError as e: show('#%s: card posted, but pinning failed (%s)' % (c['name'], e))
    return 0
