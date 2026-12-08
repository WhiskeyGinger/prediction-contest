"""📌 Strategy cards for the 🧪 TEST LAB channels (Server change workflow, action lab-pins).

Each test-lab channel gets one pinned "Strategy card": what is being tested there, its rules in plain English, and how it is
judged. mode=plan lists every channel in 🧪 TEST LAB with its topic, its latest posts and whether a card is written for it;
mode=apply posts each card and pins it, or edits the card already pinned (found by its footer MARK), so it's safe to rerun.
Cards live in CARDS below, keyed by the channel's name without its emoji ('grads-plus-shoen').
"""
from health import norm_channel
from layout import LAB

MARK = 'Strategy card'
CARDS = {}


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
