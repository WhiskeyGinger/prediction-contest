"""🥃 Whisk3y bot: the owner's server assistant as its own Discord bot, in a private 🥃┃whisk3y channel (owner + bots).

Started by the starter in every 15-minute slot (like the personal assistant); each run stays on ~13.5 minutes and checks
the channel every few seconds, so replies come in seconds. You talk to it like a person:
  * "how's everything?" → the 🩺 health board, scanner runs, results of the meme radar and the practice tests
  * "show me #graduates" → the latest posts as members see them
  * "hide #sharp-bettors", "make #fantasy-football public", "fix the topic of #rug-wallets" → it does it with the
    Odds & Ends bot (it asks first when the change is big or hard to undo)
  * "restart the free games scanner" → starts the workflow
  * coding work ("fix …", "build …") → queued as a 📝 job for the next Whisk3y check (every 2 h), which does it as a PR.
The daily Whisk3y report lands here too; answer it with "do 2", "do 1,3", "do all" or "skip 2".

It never touches #my-assistant (your personal assistant is kept apart), never places a trade or uses a wallet, never
merges pull requests, and nothing it reads or says is printed in this public repo's log (only counts).

Secrets: WHISK3Y_BOT_TOKEN (Whisk3y's own bot; paste it in #my-assistant and it is saved for you), DISCORD_BOT_TOKEN
(the Odds & Ends bot, which makes the server changes), ANTHROPIC_API_KEY, STARTER_TOKEN (start workflows, read runs).
Variables: STATUS_PING_USER_ID (owner), WHISK3Y_MODEL (default claude-sonnet-5-5).
"""
import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

import ping
import scheduled as S
import whisk3y as W
from assistant import WEB_SEARCH, ask_claude, chunks
from contest import Discord
from health import find_section, norm_channel
from server_change import CORE

CT = ZoneInfo('America/Chicago')
OWNER_GH = 'WhiskeyGinger'
CHANNEL = 'whisk3y'
ADMIN_SECTION = 'ADMIN'
TOPIC = '🔒 You and the bots only. Talk to Barkeep about the server: status, changes, restarts, jobs. Reports land here.'
MODEL = 'claude-sonnet-5-5'
HISTORY = 24                                   # recent messages in this channel = Whisk3y's short memory
VIEW, SEND, EMBED, ATTACH, HISTORY_P, REACT = 1 << 10, 1 << 11, 1 << 14, 1 << 15, 1 << 16, 1 << 6
TALK = VIEW | SEND | EMBED | ATTACH | HISTORY_P | REACT
READ_ONLY_ALLOW = VIEW | HISTORY_P | REACT
NEVER = {'my-assistant'}                       # the personal assistant stays apart: never read or changed
JOB_RE = re.compile(r'^📝 Job #(\d+)')
MEM_FOOTER = 'Whisk3y memory'
MEM_RE = re.compile(r'memory (\d+)')
MEM_MAX = 3500                                  # characters; condensed when it grows past this
RAW = 'https://raw.githubusercontent.com/%s/%s/%s/%s'

# Workflows Whisk3y may start: name → (repo, file, inputs). Long watchers are never started while one is active.
WORKFLOWS = {
    'kalshi main scan': ('Kalshi-Formula-6', 'unified-research.yml', {}),
    'kalshi pre-game check': ('Kalshi-Formula-6', 'pregame.yml', {}),
    'meme radar': ('meme-radar', 'radar.yml', {'mode': 'run'}),
    'smart money': ('meme-radar', 'smart.yml', {}),
    'rug intel': ('meme-radar', 'wallets.yml', {}),
    "mitch's": ('meme-radar', 'mitch.yml', {}),
    'cult coins': ('meme-radar', 'cult.yml', {}),
    'crunch time': ('prediction-contest', 'crunch.yml', {'mode': 'run'}),
    "pick'em": ('prediction-contest', 'contest.yml', {'mode': 'run'}),
    'fantasy football': ('prediction-contest', 'fantasy.yml', {}),
    'health check': ('prediction-contest', 'health.yml', {}),
    'insider buys': ('insider-buys', 'insider-buys.yml', {'mode': 'run'}),
    'congress trades': ('congress-trades', 'congress-trades.yml', {'mode': 'run'}),
    'free games': ('free-game-alerts', 'free-games.yml', {}),
    'lottery value': ('lottery-value', 'lottery.yml', {}),
    'team tracker': ('team-tracker', 'tracker.yml', {}),
}
WATCHERS = {'radar.yml', 'crunch.yml'}


def log(*a):
    print(*a, flush=True)


# --- GitHub ---------------------------------------------------------------------------------------------------------------
def gh(token, method, path, body=None, raw=False, opener=urllib.request.urlopen):
    req = urllib.request.Request('https://api.github.com' + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'Whisk3y'})
    with opener(req, timeout=30) as r:
        data = r.read()
        return data if raw else (json.loads(data) if data else {})


def fetch_text(url, opener=urllib.request.urlopen):
    req = urllib.request.Request(url, headers={'User-Agent': 'Whisk3y'})
    with opener(req, timeout=30) as r:
        return r.read().decode('utf-8', 'replace')


class Ctx:
    def __init__(self, env, main_api=None, gh_call=gh, fetch=fetch_text, ask=ask_claude):
        self.env = env
        self.key = (env.get('ANTHROPIC_API_KEY') or '').strip()
        self.model = (env.get('WHISK3Y_MODEL') or '').strip() or MODEL
        self.gh_token = (env.get('STARTER_TOKEN') or env.get('GITHUB_TOKEN') or '').strip()
        self.main = main_api                          # the Odds & Ends bot (server changes)
        self.gh, self.fetch, self.ask = gh_call, fetch, ask
        self.gid = None
        self.memory, self.mem_id = '', None           # long-term memory: owner's decisions and preferences
        self.community = None                         # set by main(): holds the scheduled posts
        self.me, self.owner_msg = None, None           # set by tick(): Barkeep's id and the owner message being answered
        self.save = None                              # set by main(): saves the memory message


# --- channel --------------------------------------------------------------------------------------------------------------
def ensure_channel(main, me_id, owner):
    """Find or create the private 🥃┃whisk3y channel in 🛠️ ADMIN (the Odds & Ends bot creates it). Returns (gid, channel)."""
    gid, chans = W.guild(main)
    ch = next((c for c in chans if c.get('type') == 0 and norm_channel(c['name']) == 'whisk3y'), None)
    if ch:
        return gid, ch
    admin = find_section(chans, ADMIN_SECTION)
    main_bot = main('GET', '/users/@me')['id']
    ow = [{'id': gid, 'type': 0, 'allow': '0', 'deny': str(VIEW)},
          {'id': me_id, 'type': 1, 'allow': str(TALK), 'deny': '0'},
          {'id': main_bot, 'type': 1, 'allow': str(TALK), 'deny': '0'}]
    if owner:
        ow.append({'id': owner, 'type': 1, 'allow': str(TALK), 'deny': '0'})
    body = {'name': CHANNEL, 'type': 0, 'topic': TOPIC, 'permission_overwrites': ow}
    if admin:
        body['parent_id'] = admin['id']
    ch = main('POST', '/guilds/%s/channels' % gid, body)
    log('created the 🥃┃whisk3y channel')
    return gid, ch


def memory_embed(text):
    return {'title': '🧠 What Barkeep remembers', 'color': 0xD4A017,
            'description': (text or '_Nothing yet. Tell me your decisions and preferences and I\'ll keep them here._')[:4000],
            'footer': {'text': MEM_FOOTER + ' · say "forget …" to remove something'}}


def load_memory(api, main, ch, me):
    """(message id, text) of the memory message; its id is kept in the channel topic. Made on the first run."""
    m = MEM_RE.search(ch.get('topic') or '')
    if m:
        try:
            msg = api('GET', '/channels/%s/messages/%s' % (ch['id'], m.group(1)))
            if (msg.get('author') or {}).get('id') == me:
                e = (msg.get('embeds') or [{}])[0]
                text = e.get('description') or ''
                return msg['id'], '' if text.startswith('_Nothing yet') else text
        except RuntimeError:
            pass
    msg = api('POST', '/channels/%s/messages' % ch['id'], {'embeds': [memory_embed('')], 'allowed_mentions': {'parse': []}})
    topic = re.sub(r'\s*·\s*memory \d+', '', ch.get('topic') or TOPIC) + ' · memory %s' % msg['id']
    try:
        main('PATCH', '/channels/%s' % ch['id'], {'topic': topic[:1024]})
    except RuntimeError as e:
        log('Could not save the memory id in the topic: %s' % str(e)[:120])
    return msg['id'], ''


def save_memory(api, ch, mid, text):
    api('PATCH', '/channels/%s/messages/%s' % (ch['id'], mid), {'embeds': [memory_embed(text)]})


def condense(ctx, text):
    """Shrink the memory under MEM_MAX: ask the AI to merge it; if that fails, drop the oldest lines."""
    try:
        res = ctx.ask(ctx.key, ctx.model, 'You keep a server assistant\'s long-term memory of the owner\'s decisions and preferences '
                      'about their Discord server and scanners. Merge duplicates, drop anything outdated or replaced by a newer line, '
                      'keep dates. Bullet lines starting with "- ", at most %d characters. Output only the memory.' % (MEM_MAX - 500),
                      [{'role': 'user', 'content': text}], max_tokens=1500)
        out = '\n'.join(b.get('text', '') for b in res.get('content') or [] if b.get('type') == 'text').strip()
        if out and len(out) <= MEM_MAX:
            return out
    except Exception:
        pass
    lines = text.split('\n')
    while lines and len('\n'.join(lines)) > MEM_MAX:
        lines.pop(0)
    return '\n'.join(lines)


def t_remember(ctx, args):
    note = ' '.join((args.get('note') or '').split())[:300]
    if not note:
        return 'Nothing to remember.'
    text = (ctx.memory + '\n' if ctx.memory else '') + '- %s: %s' % (dt.datetime.now(CT).strftime('%b %d'), note)
    if len(text) > MEM_MAX:
        text = condense(ctx, text)
    ctx.memory = text
    if ctx.save:
        ctx.save(text)
    return 'Saved to memory.'


def t_forget(ctx, args):
    what = (args.get('match') or '').lower().strip()
    if not what:
        return 'Say what to forget.'
    lines = [l for l in ctx.memory.split('\n') if l.strip()]
    keep = [l for l in lines if what not in l.lower()]
    if len(keep) == len(lines):
        return 'Nothing in memory matches that.'
    ctx.memory = '\n'.join(keep)
    if ctx.save:
        ctx.save(ctx.memory)
    return 'Forgot %d line%s.' % (len(lines) - len(keep), '' if len(lines) - len(keep) == 1 else 's')


def post(api, ch, text, ref=None):
    out = None
    for i, part in enumerate(chunks(text or '👍')):
        body = {'content': part, 'allowed_mentions': {'parse': []}}
        if ref and i == 0:
            body['message_reference'] = {'message_id': ref, 'fail_if_not_exists': False}
        out = api('POST', '/channels/%s/messages' % ch['id'], body)
    return out


# --- tools ------------------------------------------------------------------------------------------------------------------
def find_channel(chans, name):
    key = norm_channel(name)
    exact = [c for c in chans if c.get('type') in (0, 2, 5, 15) and norm_channel(c['name']) == key]
    return exact[0] if len(exact) == 1 else None


def t_health(ctx, args):
    """Newest 🩺 health check: its OK/WARN/BAD lines."""
    runs = ctx.gh(ctx.gh_token, 'GET', '/repos/%s/prediction-contest/actions/workflows/health.yml/runs?per_page=1' % OWNER_GH)
    run = (runs.get('workflow_runs') or [None])[0]
    if not run:
        return 'No health check has run yet.'
    jobs = ctx.gh(ctx.gh_token, 'GET', '/repos/%s/prediction-contest/actions/runs/%s/jobs' % (OWNER_GH, run['id']))
    text = ''
    for j in jobs.get('jobs') or []:
        try:
            text += ctx.gh(ctx.gh_token, 'GET', '/repos/%s/prediction-contest/actions/jobs/%s/logs' % (OWNER_GH, j['id']), raw=True).decode('utf-8', 'replace')
        except (urllib.error.URLError, OSError):
            pass
    lines = [re.sub(r'^\S+\s', '', l) for l in text.splitlines() if re.search(r'\s(OK|WARN|BAD|OFF)\s', l)]
    return 'Health check from %s (%s):\n%s' % (run['created_at'], run.get('conclusion') or run.get('status'), '\n'.join(lines[:60]) or '(no lines found)')


def t_runs(ctx, args):
    """Latest runs of every workflow in one repo."""
    repo = args.get('repo', '')
    if repo not in {r for r, _, _ in WORKFLOWS.values()} | {'prediction-contest'}:
        return 'Unknown repo. Use one of: ' + ', '.join(sorted({r for r, _, _ in WORKFLOWS.values()}))
    runs = ctx.gh(ctx.gh_token, 'GET', '/repos/%s/%s/actions/runs?per_page=40' % (OWNER_GH, repo)).get('workflow_runs') or []
    seen, out = set(), []
    for r in runs:
        if r['name'] in seen:
            continue
        seen.add(r['name'])
        out.append('%s: %s %s, started %s' % (r['name'], r['status'], r.get('conclusion') or '', r['created_at']))
    return '\n'.join(out) or 'No runs.'


def t_restart(ctx, args):
    name = (args.get('workflow') or '').lower().strip()
    if name not in WORKFLOWS:
        return 'Unknown workflow. I can start: ' + ', '.join(WORKFLOWS)
    repo, file, inputs = WORKFLOWS[name]
    if file in WATCHERS:
        active = ctx.gh(ctx.gh_token, 'GET', '/repos/%s/%s/actions/workflows/%s/runs?per_page=5' % (OWNER_GH, repo, file)).get('workflow_runs') or []
        if any(r['status'] in ('queued', 'in_progress', 'waiting', 'pending') for r in active):
            return '%s is already running or waiting; starting another would just be cancelled.' % name
    body = {'ref': 'main'}
    if inputs:
        body['inputs'] = inputs
    ctx.gh(ctx.gh_token, 'POST', '/repos/%s/%s/actions/workflows/%s/dispatches' % (OWNER_GH, repo, file), body)
    return 'Started %s (%s/%s).' % (name, repo, file)


def t_server(ctx, args):
    """Every channel: section, private/public/read-only, days since the last post, topic."""
    gid, chans = W.guild(ctx.main)
    cats = {c['id']: c for c in chans if c.get('type') == 4}
    out = []
    for c in sorted(chans, key=lambda c: (cats.get(c.get('parent_id'), {}).get('position', -1), c.get('position', 0))):
        if c.get('type') == 4:
            continue
        vis = 'private' if W.is_private(c, gid, chans) else ('read-only' if is_read_only(c, gid) else 'public')
        last = c.get('last_message_id')
        age = round((time.time() * 1000 - ((int(last) >> 22) + 1420070400000)) / 86400000, 1) if last else None
        out.append('%s | %s | %s | last post %s | %s' % (cats.get(c.get('parent_id'), {}).get('name', '(no section)'), c['name'], vis,
                                                       '%s days ago' % age if age is not None else 'never', (c.get('topic') or '')[:80]))
    return '\n'.join(out)


def is_read_only(c, gid):
    ow = next((o for o in c.get('permission_overwrites') or [] if o.get('id') == gid), None)
    return bool(ow) and int(ow.get('deny') or 0) & SEND


def t_read(ctx, args):
    gid, chans = W.guild(ctx.main)
    c = find_channel(chans, args.get('channel', ''))
    if not c:
        return 'No single channel by that name.'
    if norm_channel(c['name']) in NEVER:
        return 'That is the personal assistant\'s channel; Whisk3y keeps out of it.'
    msgs = ctx.main('GET', '/channels/%s/messages?limit=%d' % (c['id'], max(1, min(int(args.get('limit') or 5), 15)))) or []
    return '#%s, newest first:\n%s' % (c['name'], '\n'.join(l for m in msgs for l in W.show(m))[:6000])


def t_results(ctx, args):
    """Paper results: meme radar + practice tests (public data branches), Kalshi (private, via the token)."""
    which = (args.get('which') or 'meme').lower()
    try:
        if which == 'meme':
            s = json.loads(ctx.fetch(RAW % (OWNER_GH, 'meme-radar', 'radar-data', 'summary.json')))
            keep = {k: s[k] for k in s if any(w in k for w in ('scoreboard', 'smart_signal', 'graduate_filters', 'bot_dry_run', 'version', 'updated'))}
            return json.dumps(keep)[:6000]
        if which == 'wallets':
            f = json.loads(ctx.fetch(RAW % (OWNER_GH, 'meme-radar', 'wallets-data', 'flagged.json')))
            sm = json.loads(ctx.fetch(RAW % (OWNER_GH, 'meme-radar', 'smart-data', 'smart.json')))
            cr = json.loads(ctx.fetch(RAW % (OWNER_GH, 'meme-radar', 'smart-data', 'creators.json')))
            return 'Rug Intel: %d flagged, %d on watch (rule: %s). Smart Money: %d smart, %d on watch. Proven creators: %d proven, %d flagged.' % (
                len(f['flagged']), len(f['watch']), f['rule'], len(sm['smart']), len(sm['watch']), len(cr['proven']), len(cr['flagged']))
        if which == 'kalshi':
            out = []
            for name in ('paper_summary.json', 'shadow_summary.json'):
                d = ctx.gh(ctx.gh_token, 'GET', '/repos/%s/Kalshi-Formula-6/contents/%s?ref=research-data' % (OWNER_GH, name))
                import base64
                out.append('%s: %s' % (name, base64.b64decode(d['content']).decode()[:3000]))
            return '\n'.join(out)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        return 'Couldn\'t read those results just now (%s).' % type(e).__name__
    return 'Use which = meme, wallets or kalshi.'


def t_change(ctx, args):
    """Server changes through the Odds & Ends bot. kinds: private, public_read_only, public, move, rename, topic, delete."""
    kind = args.get('kind', '')
    gid, chans = W.guild(ctx.main)
    c = find_channel(chans, args.get('channel', ''))
    if not c:
        return 'No single channel by that name (no change made).'
    n = norm_channel(c['name'])
    if n in NEVER:
        return 'That is the personal assistant\'s channel; Whisk3y keeps out of it.'
    me_bot = ctx.main('GET', '/users/@me')['id']
    keep = [o for o in c.get('permission_overwrites') or [] if o.get('id') != gid]
    if kind == 'private':
        if not any(o.get('id') == me_bot for o in keep):
            keep.append({'id': me_bot, 'type': 1, 'allow': str(TALK), 'deny': '0'})
        ctx.main('PATCH', '/channels/%s' % c['id'], {'permission_overwrites': [{'id': gid, 'type': 0, 'allow': '0', 'deny': str(VIEW)}] + keep})
        return '#%s is now private (you and the bots only). Note: a later full layout run files private channels under 🧪 TEST LAB unless layout.py names them.' % c['name']
    if kind in ('public_read_only', 'public'):
        ev = {'id': gid, 'type': 0, 'allow': str(READ_ONLY_ALLOW), 'deny': str(SEND)} if kind == 'public_read_only' else \
             {'id': gid, 'type': 0, 'allow': str(VIEW | HISTORY_P), 'deny': '0'}
        ctx.main('PATCH', '/channels/%s' % c['id'], {'permission_overwrites': [ev] + keep})
        return '#%s is now %s.' % (c['name'], 'public, read-only for members' if kind == 'public_read_only' else 'public, members can type')
    if kind == 'move':
        sec = next((x for x in chans if x.get('type') == 4 and norm_channel(x['name']).find(norm_channel(args.get('section', ''))) >= 0
                    and norm_channel(args.get('section', ''))), None)
        if not sec:
            return 'No section matching %r.' % args.get('section')
        ctx.main('PATCH', '/channels/%s' % c['id'], {'parent_id': sec['id'], 'lock_permissions': False})
        return 'Moved #%s into %s (its permissions are unchanged).' % (c['name'], sec['name'])
    if kind == 'rename':
        new = (args.get('text') or '').strip()
        if not new:
            return 'Rename needs the new name.'
        ctx.main('PATCH', '/channels/%s' % c['id'], {'name': new[:100]})
        return 'Renamed #%s to #%s.' % (c['name'], new[:100])
    if kind == 'topic':
        ctx.main('PATCH', '/channels/%s' % c['id'], {'topic': (args.get('text') or '')[:1024]})
        return 'Topic of #%s updated.' % c['name']
    if kind == 'delete':
        if n in CORE:
            return '#%s is a core channel and is never deleted.' % c['name']
        if not args.get('confirmed'):
            return 'Deleting #%s cannot be undone. Ask the owner to confirm, then call again with confirmed=true.' % c['name']
        ctx.main('DELETE', '/channels/%s' % c['id'])
        return 'Deleted #%s.' % c['name']
    return 'Unknown kind.'


DRAFT_RE = re.compile(r'^📣 Draft for <#(\d+)>(?: \([^()]*· ((?:daily|weekly|monthly) \S+ \d\d:\d\d)\))?:\n([\s\S]*)\n-# Say "post it" to publish')
NO_POST = NEVER | {'mod-log', 'whisk3y'}


def t_draft(ctx, args, api=None, ch=None):
    """Show the owner exactly what would be posted, and where. Nothing is published here."""
    gid, chans = W.guild(ctx.main)
    c = find_channel(chans, args.get('channel', ''))
    text = (args.get('text') or '').strip()
    if not c or c.get('type') not in (0, 5):
        return 'No single text channel by that name.'
    if norm_channel(c['name']) in NO_POST:
        return 'Barkeep never posts in #%s.' % c['name']
    if not text or len(text) > 1700:
        return 'The post needs text, at most 1,700 characters.'
    when = ''
    if args.get('every'):
        plan = S.parse(args['every'], args.get('day'), args.get('time'))
        if not plan:
            return 'Unclear schedule. every = daily, weekly (day = Monday to Sunday) or monthly (day = 1 to 28), time = HH:MM, 24-hour, Central.'
        when = ' (%s · %s)' % (S.label(plan), plan)
    post(api, ch, '📣 Draft for <#%s>%s:\n%s\n-# Say "post it" to publish, or tell me what to change.' % (c['id'], when, text))
    return 'The draft is already shown in the chat; don\'t repeat it. Wait for the owner\'s answer.'


def put_post(ctx, api, cid, text):
    body = {'content': text, 'allowed_mentions': {'parse': []}}
    try:
        return api('POST', '/channels/%s/messages' % cid, body)
    except RuntimeError as e:
        if '403' not in str(e):
            raise
        # a channel where only bots write: the Odds & Ends bot lets Barkeep in there, nobody else
        ctx.main('PUT', '/channels/%s/permissions/%s' % (cid, ctx.me), {'type': 1, 'allow': str(TALK), 'deny': '0'})
        return api('POST', '/channels/%s/messages' % cid, body)


def t_scheduled(ctx, args, api=None, ch=None):
    """List the scheduled posts, or end one."""
    posts = (ctx.community.state.get('posts') or []) if ctx.community else []
    if args.get('stop'):
        gone = [p for p in posts if p['id'] == int(args['stop'])]
        if not gone:
            return 'No scheduled post with that number.'
        posts.remove(gone[0])
        ctx.community.save_state()
        return 'Ended #%d.' % gone[0]['id']
    return '\n'.join('#%d in <#%s>, %s: %s' % (p['id'], p['ch'], S.label(p['when']), p['text'][:150]) for p in posts) or 'No scheduled posts.'


def t_publish(ctx, args, api=None, ch=None):
    """Publish the newest draft, word for word. Only a draft from BEFORE the owner's latest message counts, so he has seen it."""
    seen = int(ctx.owner_msg or 0)
    msgs = sorted(api('GET', '/channels/%s/messages?limit=50' % ch['id']) or [], key=lambda m: int(m['id']), reverse=True)
    for m in msgs:
        text = W.untag(m.get('content'))
        if (m.get('author') or {}).get('id') != ctx.me or not text.startswith(('📣 Draft for', '✅ Posted in', '✅ Scheduled')):
            continue
        d = DRAFT_RE.match(text)
        if not d:
            break                                     # the newest draft is already published
        if int(m['id']) >= seen:
            return 'The owner has not seen this draft yet. Wait for the answer.'
        cid, plan, text = d.groups()
        if plan:
            if not ctx.community or not ctx.community.state_mid:
                return 'Scheduled posts are not available right now (the state file in #mod-log could not be opened).'
            n = S.add(ctx.community.state, cid, text, plan, dt.datetime.now(CT))
            if not n:
                return 'There are already %d scheduled posts. Remove one first.' % S.MAX
            ctx.community.save_state()
            post(api, ch, '✅ Scheduled #%d in <#%s>, %s. Say "stop scheduled post %d" to end it.' % (n, cid, S.label(plan), n))
            return 'Scheduled and confirmed in the chat; don\'t repeat it.'
        out = put_post(ctx, api, cid, text)
        post(api, ch, '✅ Posted in <#%s>. Say "take it down" to delete it. (post %s)' % (cid, out['id']))
        return 'Published and confirmed in the chat; don\'t repeat it.'
    return 'There is no open draft. Write one with draft_post first.'


def t_unpost(ctx, args, api=None, ch=None):
    """Delete Barkeep's own newest post made through a draft. Never anyone else's."""
    for m in sorted(api('GET', '/channels/%s/messages?limit=50' % ch['id']) or [], key=lambda m: int(m['id']), reverse=True):
        text = W.untag(m.get('content'))
        if (m.get('author') or {}).get('id') != ctx.me:
            continue
        if text.startswith('🗑️ Taken down'):
            break
        p = re.match(r'^✅ Posted in <#(\d+)>.*\(post (\d+)\)$', text, re.S)
        if p:
            api('DELETE', '/channels/%s/messages/%s' % p.groups())
            post(api, ch, '🗑️ Taken down from <#%s>.' % p.group(1))
            return 'Deleted and confirmed in the chat; don\'t repeat it.'
    return 'No recent post of mine to take down.'


IN_CHAT = {'draft_post': t_draft, 'publish_post': t_publish, 'delete_post': t_unpost, 'scheduled_posts': t_scheduled}


def t_job(ctx, args, api=None, ch=None):
    text = (args.get('description') or '').strip()
    if not text:
        return 'A job needs a description.'
    msgs = api('GET', '/channels/%s/messages?limit=100' % ch['id']) or []
    n = max([int(m.group(1)) for m in (JOB_RE.match(W.untag(x.get('content'))) for x in msgs) if m] + [0]) + 1
    post(api, ch, '📝 Job #%d for Whisk3y\'s next check (within 2 hours): %s' % (n, text[:1500]))
    return 'Queued as job #%d (already posted in the channel; don\'t repeat it).' % n


TOOLS = [
    {'name': 'health', 'description': 'The newest 🩺 health check of every scanner and system (OK/WARN/BAD lines).',
     'input_schema': {'type': 'object', 'properties': {}}},
    {'name': 'runs', 'description': 'Latest GitHub run of each workflow in one repo.',
     'input_schema': {'type': 'object', 'properties': {'repo': {'type': 'string', 'enum': sorted({r for r, _, _ in WORKFLOWS.values()})}}, 'required': ['repo']}},
    {'name': 'restart', 'description': 'Start a scanner/workflow now.',
     'input_schema': {'type': 'object', 'properties': {'workflow': {'type': 'string', 'enum': list(WORKFLOWS)}}, 'required': ['workflow']}},
    {'name': 'server', 'description': 'Every channel on the server: section, private/public/read-only, last post, topic.',
     'input_schema': {'type': 'object', 'properties': {}}},
    {'name': 'read_channel', 'description': 'The latest posts in a channel as members see them (text, cards, buttons).',
     'input_schema': {'type': 'object', 'properties': {'channel': {'type': 'string'}, 'limit': {'type': 'integer'}}, 'required': ['channel']}},
    {'name': 'results', 'description': 'Paper results. which=meme (radar, graduates, practice tests, smart signal, filters, bot dry run), '
                                       'wallets (Rug Intel / Smart Money / proven creators counts), kalshi (paper + practice summaries).',
     'input_schema': {'type': 'object', 'properties': {'which': {'type': 'string', 'enum': ['meme', 'wallets', 'kalshi']}}, 'required': ['which']}},
    {'name': 'change_server', 'description': 'Change a channel through the Odds & Ends bot. kind: private | public_read_only | public | '
                                             'move (section) | rename (text) | topic (text) | delete (confirmed).',
     'input_schema': {'type': 'object', 'properties': {'kind': {'type': 'string', 'enum': ['private', 'public_read_only', 'public', 'move', 'rename', 'topic', 'delete']},
                                                       'channel': {'type': 'string'}, 'section': {'type': 'string'}, 'text': {'type': 'string'},
                                                       'confirmed': {'type': 'boolean'}}, 'required': ['kind', 'channel']}},
    {'name': 'remember', 'description': 'Save a lasting decision or preference of the owner about the server, scanners or how '
                                        'Whisk3y should work (e.g. "#sharp-bettors stays private", "no pings on weekends"), so '
                                        'it is remembered in every future chat and by the daily checks. Server matters only: '
                                        'never anything personal, no passwords, keys or money details. Use it whenever the owner '
                                        'decides or states something worth keeping; don\'t ask first.',
     'input_schema': {'type': 'object', 'properties': {'note': {'type': 'string'}}, 'required': ['note']}},
    {'name': 'forget', 'description': 'Remove memory lines containing this text (when the owner changes their mind or says forget).',
     'input_schema': {'type': 'object', 'properties': {'match': {'type': 'string'}}, 'required': ['match']}},
    {'name': 'queue_job', 'description': 'Queue coding or bigger work (fix a bug, build or change a scanner, open a PR) for Whisk3y\'s next '
                                         'check, which runs every 2 hours and does it as a pull request.',
     'input_schema': {'type': 'object', 'properties': {'description': {'type': 'string'}}, 'required': ['description']}},
]
TOOLS += [
    {'name': 'draft_post', 'description': 'Write a post for a server channel and show it to the owner as a draft. Use it whenever the owner '
                                          'wants something posted or announced. For a repeating post add every, day and time (Central). The same text is '
                                          'posted each time. Nothing is published yet.',
     'input_schema': {'type': 'object', 'properties': {'channel': {'type': 'string'}, 'text': {'type': 'string'},
                                                       'every': {'type': 'string', 'enum': ['daily', 'weekly', 'monthly']},
                                                       'day': {'type': 'string', 'description': 'weekly: Monday to Sunday; monthly: 1 to 28'},
                                                       'time': {'type': 'string', 'description': 'HH:MM, 24-hour, Central time'}}, 'required': ['channel', 'text']}},
    {'name': 'publish_post', 'description': 'Publish the newest draft exactly as shown. Only when the owner clearly says yes to it in the latest message.',
     'input_schema': {'type': 'object', 'properties': {}}},
    {'name': 'scheduled_posts', 'description': 'List the repeating posts. stop = number of the one to end when the owner asks for that.',
     'input_schema': {'type': 'object', 'properties': {'stop': {'type': 'integer'}}}},
    {'name': 'delete_post', 'description': 'Take down your own latest published post when the owner asks.',
     'input_schema': {'type': 'object', 'properties': {}}},
]
RUN = {'health': t_health, 'runs': t_runs, 'restart': t_restart, 'server': t_server, 'read_channel': t_read,
       'results': t_results, 'change_server': t_change, 'remember': t_remember, 'forget': t_forget}


def system_prompt(now, memory=''):
    return ('You are 🥃 Barkeep (the owner and older notes may still say Whisk3y), the owner\'s assistant for running their Discord server "Odds & Ends" (scanners for Kalshi '
            'prediction markets, insider and Congress trades, sports, free games, lotteries, Solana meme coins). You talk '
            'with the owner in a private channel. They are new to prediction markets and read on a phone: answer short, '
            'plain English, most important first. Now: %s Central.\n'
            'Use your tools to look things up instead of guessing. You may make server changes the owner asks for. Before a '
            'change members will notice that the owner did not clearly ask for, or anything that can\'t be undone (deleting), '
            'ask first. Coding work (fixing bugs, building or changing scanners, formulas) goes to queue_job: the 2-hourly '
            'Whisk3y check does it as a pull request the owner merges. Never place a trade, use a wallet, merge a pull '
            'request, or touch #my-assistant (the owner\'s personal assistant, kept apart). Formula or pick-rule changes and '
            'anything costing money or Odds API credits need the owner\'s clear OK. The daily Whisk3y report is answered '
            'with "do 2" / "skip 2"; those are handled automatically, you don\'t need to act on them.\n'
            'Posting in channels: always draft_post first, then publish_post after the owner says yes. If the owner wants changes, make '
            'a new draft. Write as Barkeep, a bot, never as the owner. No made-up results, no promises of profit, no coin calls: those '
            'come from the scanners. You cannot ping everyone.\n'
            'Long-term memory: when the owner decides or states something lasting about the server (what stays private, how '
            'often things should post, what they like or dislike in a channel, plans), save it with remember; when they change '
            'their mind, forget the old line and remember the new one. Follow what is in memory.\n'
            'WHAT YOU REMEMBER:\n%s' % (now.strftime('%a %b %d, %I:%M %p'), memory or '(nothing yet)'))


def tool_loop(ctx, msgs, api, ch):
    text = ''
    tools = TOOLS + [WEB_SEARCH]
    for _ in range(8):
        try:
            res = ctx.ask(ctx.key, ctx.model, system_prompt(dt.datetime.now(CT), ctx.memory), msgs, tools=tools)
        except urllib.error.HTTPError as e:
            if e.code == 400 and WEB_SEARCH in tools:
                tools = TOOLS
                continue
            return '⚠️ My AI brain said no (error %d). Try again in a minute.' % e.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return '⚠️ Couldn\'t reach my AI brain just now. Try again in a minute.'
        content = res.get('content') or []
        text = '\n'.join(b.get('text', '') for b in content if b.get('type') == 'text').strip()
        uses = [b for b in content if b.get('type') == 'tool_use']
        if not uses or res.get('stop_reason') != 'tool_use':
            return text
        msgs.append({'role': 'assistant', 'content': content})
        results = []
        for u in uses:
            try:
                out = IN_CHAT[u['name']](ctx, u.get('input') or {}, api, ch) if u['name'] in IN_CHAT else \
                    t_job(ctx, u.get('input') or {}, api, ch) if u['name'] == 'queue_job' else RUN[u['name']](ctx, u.get('input') or {})
            except RuntimeError as e:
                out = 'That failed: %s' % str(e)[:300]
            except Exception as e:                    # never let a traceback quote anything into the public log
                out = 'That failed (%s).' % type(e).__name__
            log('tool', u['name'])
            results.append({'type': 'tool_result', 'tool_use_id': u['id'], 'content': str(out)[:8000]})
        msgs.append({'role': 'user', 'content': results})
    return text or 'I ran out of steps on that one. Try asking in smaller pieces.'


def history(msgs, me, owner, relays=()):
    """Recent channel messages (oldest first) as a chat: owner = user, Whisk3y = assistant. Reports become text."""
    out = []
    for m in msgs:
        a = (m.get('author') or {}).get('id')
        kind, said = W.owner_text(m, owner, relays)
        if any(MEM_FOOTER in ((e.get('footer') or {}).get('text') or '') for e in m.get('embeds') or []):
            continue
        text = said if kind else m.get('content') or ''
        for e in m.get('embeds') or []:
            text += '\n' + (e.get('description') or '') + '\n' + '\n'.join('%s: %s' % (f.get('name'), f.get('value')) for f in e.get('fields') or [])
        text = text.strip()[:2000]
        if not text or not (kind or a == me):
            continue
        role = 'user' if kind else 'assistant'
        if out and out[-1]['role'] == role:
            out[-1]['content'] += '\n' + text
        else:
            out.append({'role': role, 'content': text})
    while out and out[0]['role'] != 'user':
        out.pop(0)
    return out


BAN = re.compile(r'^(ban|unban) (\d{17,20})$')      # sent by the owner's tap on the dashboard
CANCEL = re.compile(r'^cancel job #?(\d+)\s*$', re.I)


def tick(api, ch, me, owner, ctx, state):
    relays = getattr(ctx, 'relays', ())
    new = api('GET', '/channels/%s/messages?after=%s&limit=50' % (ch['id'], state['last_id'])) or []
    for msg in sorted(new, key=lambda m: int(m['id'])):
        state['last_id'] = msg['id']
        kind, text = W.owner_text(msg, owner, relays)
        if not kind or msg.get('type', 0) not in (0, 19):
            continue
        text = text.strip()
        log('owner message: %d characters' % len(text))   # length only: nothing you write is printed
        if kind == 'job':                         # added on the dashboard: straight into the job list, no AI needed
            t_job(ctx, {'description': text}, api, ch)
            continue
        stop = CANCEL.match(text)
        if stop:
            post(api, ch, '⚠️ Job #%s: cancelled by you.' % stop.group(1))
            continue
        ban = BAN.match(text)
        if ban and ban.group(2) not in (me, owner):
            path = '/guilds/%s/bans/%s' % (state.get('gid'), ban.group(2))
            try:
                ctx.main(*(('PUT', path, {'delete_message_seconds': 3600}) if ban.group(1) == 'ban' else ('DELETE', path)))
                post(api, ch, '🔨 Banned <@%s>, as you asked.' % ban.group(2) if ban.group(1) == 'ban' else '♻️ Ban lifted for <@%s>.' % ban.group(2))
            except RuntimeError as e:
                post(api, ch, '⚠️ That did not work: %s' % str(e)[:150])
            continue
        cmd = W.parse_cmd(text)
        if cmd:                                   # an answer to the daily report: the 2-hourly check carries it out
            nums = 'everything' if cmd[1] == 'all' else ', '.join('#%d' % n for n in cmd[1])
            post(api, ch, ('👍 Got it: I\'ll do %s on my next check (within 2 hours) and confirm here.' if cmd[0] == 'do'
                           else '👌 Skipping %s.') % nums, ref=msg['id'])
            continue
        if not text:
            if not (msg.get('attachments') or msg.get('embeds') or msg.get('sticker_items')) and not state.get('intent_notice'):
                state['intent_notice'] = True
                log('owner message arrived empty: Message Content Intent is off for the Whisk3y bot')
                post(api, ch, '👋 I can see you wrote something, but Discord hides the text from me. One-time fix (30 seconds): '
                              'discord.com/developers/applications → **Whisk3y** → **Bot** → turn on **Message Content Intent** → '
                              '**Save Changes**. Then write to me again.', ref=msg['id'])
            continue
        if not ctx.key:
            post(api, ch, '🧠 My AI brain isn\'t connected (ANTHROPIC_API_KEY is missing).', ref=msg['id'])
            continue
        try:
            api('POST', '/channels/%s/typing' % ch['id'])
        except RuntimeError:
            pass
        recent = sorted(api('GET', '/channels/%s/messages?limit=%d&before=%s' % (ch['id'], HISTORY, msg['id'])) or [], key=lambda m: int(m['id']))
        convo = history(recent, me, owner, relays) + [{'role': 'user', 'content': text[:4000]}]
        if len(convo) > 1 and convo[-2]['role'] == 'user':          # keep roles alternating
            convo[-2:] = [{'role': 'user', 'content': convo[-2]['content'] + '\n' + text[:4000]}]
        ctx.me, ctx.owner_msg = me, msg['id']
        reply = tool_loop(ctx, convo, api, ch)
        post(api, ch, reply, ref=msg['id'])
        state['replies'] += 1


def main(env=os.environ, api=None, main_api=None, sleep=time.sleep, ctx=None):
    token = (env.get('WHISK3Y_BOT_TOKEN') or '').strip()
    if not token:
        log('WHISK3Y_BOT_TOKEN is not set yet: create the Whisk3y bot and paste its token in #my-assistant (it is saved for you).')
        return 0
    if not env.get('DISCORD_BOT_TOKEN'):
        log('DISCORD_BOT_TOKEN is missing.')
        return 1
    api = api or Discord(token)
    main_api = main_api or Discord(env['DISCORD_BOT_TOKEN'])
    ctx = ctx or Ctx(env, main_api)
    owner = (env.get('OWNER_ID') or '').strip()
    me = api('GET', '/users/@me')['id']
    if not owner:                                  # no STATUS_PING_USER_ID variable: the server owner is the owner
        gid0 = main_api('GET', '/users/@me/guilds')[0]['id']
        owner = str(main_api('GET', '/guilds/%s' % gid0).get('owner_id') or '')
    try:
        gid, ch = ensure_channel(main_api, me, owner)
    except RuntimeError as e:
        log('Could not find or make the channel: %s' % str(e)[:200])
        return 1
    ctx.relays = W.relay_ids(env, main_api)       # 💻 what the owner types on the dashboard arrives through this bot
    api = ping.wrap(api, [ch['id']], owner, env)   # 🔔 every new post in #whisk3y @mentions the owner
    try:
        latest = api('GET', '/channels/%s/messages?limit=30' % ch['id']) or []
    except RuntimeError as e:
        log('Whisk3y can\'t read its channel yet (%s). Is the Whisk3y bot invited to the server?' % str(e)[:120])
        return 1
    mine = [m for m in latest if (m.get('author') or {}).get('id') == me]
    if not latest:
        post(api, ch, '🥃 **Barkeep here.** This is our private channel. Ask me how everything is running, to show you a channel, '
                      'to hide, move or fix a channel, or to restart a scanner. Bigger work (bug fixes, new features) I queue for '
                      'my 2-hourly check, which does it as a pull request. My daily report lands here at 1:34 PM: answer it with '
                      '`do 2`, `do 1,3`, `do all` or `skip 2`.')
        latest = api('GET', '/channels/%s/messages?limit=1' % ch['id']) or []
        mine = latest
    state = {'last_id': max((m['id'] for m in mine), key=int) if mine else max((m['id'] for m in latest), key=int, default='0'),
             'replies': 0, 'gid': gid}
    import barkeep
    try:                                           # 🥃 name, Moderator role and access; never stops the bot
        barkeep.setup(main_api, api, gid, me, main_api('GET', '/guilds/%s/channels' % gid) or [], env, log)
    except Exception as e:
        log('Barkeep setup skipped: %s' % type(e).__name__)
    try:
        ctx.mem_id, ctx.memory = load_memory(api, main_api, ch, me)
        ctx.save = lambda text: save_memory(api, ch, ctx.mem_id, text)
    except RuntimeError as e:
        log('Memory unavailable this run: %s' % str(e)[:120])
    community = None
    try:                                           # 🏘️ mod log, member questions, tickets, levels, weekly poll
        if (env.get('COMMUNITY') or '').lower() == 'off':
            raise RuntimeError('switched off')
        import community as C
        from assistant import Discord as FileDiscord
        community = C.Community(FileDiscord(env['DISCORD_BOT_TOKEN']), api, owner, me, gid, ctx, log, env=env)
        community.setup(main_api('GET', '/guilds/%s/channels' % gid) or [], ch)
        ctx.me, ctx.community = me, community
    except RuntimeError as e:
        log('Community kit off this run: %s' % str(e)[:150])
        community = None
    minutes = float(env.get('RUN_MINUTES') or 13.5)
    poll = float(env.get('POLL_SECONDS') or 5)
    end = time.monotonic() + minutes * 60
    log('Whisk3y on (AI %s), listening after message %s.' % ('on' if ctx.key else 'OFF', state['last_id']))
    while True:
        try:
            tick(api, ch, me, owner, ctx, state)
        except RuntimeError as e:
            log('Check failed:', str(e)[:120])
        except Exception as e:
            log('Check failed: %s' % type(e).__name__)
        if ctx.community and ctx.community.state_mid:
            try:                                       # 📅 posts the owner approved with a schedule
                S.tick(ctx.community.state, dt.datetime.now(CT), lambda cid, text: put_post(ctx, api, cid, text), ctx.community.save_state, log)
            except Exception as e:
                log('Scheduled posts failed: %s' % type(e).__name__)
        if community:
            for job in (community.fast, community.slow):
                try:
                    job()
                except RuntimeError as e:
                    log('Community %s failed: %s' % (job.__name__, str(e)[:120]))
                except Exception as e:
                    log('Community %s failed: %s' % (job.__name__, type(e).__name__))
        if time.monotonic() + poll >= end:
            break
        sleep(poll)
    log('Done: %d replies.' % state['replies'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
