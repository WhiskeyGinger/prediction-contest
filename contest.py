"""Prediction contest: weekly NFL Pick'em polls in Discord, scored automatically, with a season leaderboard.

Runs on a schedule (no always-on hosting): each run posts the week's polls once, scores polls whose games are final,
and posts the leaderboard when a week is fully scored. Uses ESPN's public scoreboard and a Discord bot token (REST only).
"""
import datetime as dt, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ESPN='https://site.api.espn.com/apis/site/v2/sports/football/nfl/'
API='https://discord.com/api/v10'
STATE_PATH=Path(os.environ.get('STATE_PATH','.state/contest.json'))
CHANNEL_NAME=os.environ.get('CONTEST_CHANNEL','prediction-contest')
MAX_POLLS=int(os.environ.get('MAX_POLLS','6') or 6)
MIN_LEAD_H=3          # don't open a poll for a game starting within 3 hours
PING_ROLE_ID=os.environ.get('PING_ROLE_ID','').strip()   # 🔔 Pick'em role from onboarding
CENTRAL=ZoneInfo('America/Chicago')   # CDT (UTC-5) in summer and fall, CST (UTC-6) in winter
NO_CONTEST_H=48      # a game still not final this long after its scheduled kickoff counts as no contest
LEGACY_SEASON='2026' # standings saved before seasons were tracked all belong to the 2026 season

def ping(msg):
    if not PING_ROLE_ID.isdigit(): return msg
    return dict(msg,content='<@&%s> '%PING_ROLE_ID+msg.get('content',''),allowed_mentions={'parse':[],'roles':[PING_ROLE_ID]})

REWARDS=os.environ.get('PICKEM_REWARDS','on').lower()!='off'   # 🏆 champ / season / streak roles (rewards.py)
UA='DiscordBot (https://github.com/WhiskeyGinger/prediction-contest, 1.0)'

# --- HTTP ---------------------------------------------------------------------------------------------------------------------
class Discord:
    def __init__(self, token, opener=urllib.request.urlopen, sleep=time.sleep):
        self.token=token; self.opener=opener; self.sleep=sleep
    def __call__(self, method, path, body=None, attempts=4):
        for a in range(attempts):
            req=urllib.request.Request(API+path,data=json.dumps(body).encode() if body is not None else None,method=method,
                                       headers={'Authorization':'Bot '+self.token,'User-Agent':UA,'Content-Type':'application/json'})
            try:
                with self.opener(req,timeout=30) as r:
                    raw=r.read(); return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code==429:
                    try: wait=float(json.loads(e.read() or b'{}').get('retry_after',1))
                    except ValueError: wait=1.0
                    self.sleep(min(wait,30)); continue
                if e.code>=500 and a<attempts-1: self.sleep(2**a); continue
                try: detail=e.read().decode()[:300]
                except Exception: detail=''
                raise RuntimeError('Discord %d on %s %s: %s'%(e.code,method,path.split('?')[0],detail)) from None
        raise RuntimeError('discord: too many retries for '+path)
    def upload(self, path, body, files):
        """POST a message with attached files (multipart). Raises on failure, like __call__."""
        import cardkit
        data,ctype=cardkit.multipart(body,files)
        req=urllib.request.Request(API+path,data=data,method='POST',headers={'Authorization':'Bot '+self.token,'User-Agent':UA,'Content-Type':ctype})
        try:
            with self.opener(req,timeout=60) as r: raw=r.read(); return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e: raise RuntimeError('Discord %d on upload'%e.code) from None

def espn(path, opener=urllib.request.urlopen):
    req=urllib.request.Request(ESPN+path,headers={'User-Agent':'Mozilla/5.0 (PredictionContest/1.0)'})
    with opener(req,timeout=30) as r: return json.loads(r.read().decode())

# --- games ----------------------------------------------------------------------------------------------------------------------
def games(board):
    """Games from an ESPN scoreboard: id, kickoff, away/home names, spread, status, winner abbreviation."""
    out=[]
    for e in board.get('events',[]):
        c=(e.get('competitions') or [{}])[0]; teams={t.get('homeAway'):t for t in c.get('competitors',[])}
        if 'home' not in teams or 'away' not in teams: continue
        def team(t): tm=t.get('team',{}); return {'abbr':tm.get('abbreviation'),'name':tm.get('shortDisplayName') or tm.get('displayName'),'full':tm.get('displayName')}
        st=(c.get('status') or e.get('status') or {}).get('type',{})
        winner=next((t['team']['abbreviation'] for t in c['competitors'] if t.get('winner')),None)
        odds=(c.get('odds') or [{}])[0]; spread=odds.get('spread')
        try: spread=abs(float(spread))
        except (TypeError,ValueError): spread=None
        out.append({'id':str(e['id']),'kickoff':e['date'],'away':team(teams['away']),'home':team(teams['home']),'spread':spread,
                    'final':bool(st.get('completed')),'state':st.get('state'),'winner':winner})
    return out

def kickoff(g): return dt.datetime.fromisoformat(g['kickoff'].replace('Z','+00:00'))

def nfl_season(when):
    """NFL season a date belongs to: the season that starts in September runs into February of the next year."""
    return str(when.year if when.month>=3 else when.year-1)

def season_of(week_key):
    """Season of a week key ('2026-2-14' -> '2026')."""
    return str(week_key).split('-')[0]

def standings(s, season):
    """[(uid, player, {'points','picks'})] for one season, best first."""
    rows=[(uid,pl,pl['seasons'][season]) for uid,pl in s['players'].items() if season in pl.get('seasons',{})]
    return sorted(rows,key=lambda r:(-r[2]['points'],r[2]['picks']))

def pick_games(gs, now, n=MAX_POLLS):
    """Up to n upcoming games, closest point spreads first (most interesting), shown in kickoff order."""
    up=[g for g in gs if g['state']=='pre' and kickoff(g)-now>=dt.timedelta(hours=MIN_LEAD_H)]
    up.sort(key=lambda g:(g['spread'] if g['spread'] is not None else 99,kickoff(g)))
    return sorted(up[:n],key=kickoff)

# --- state ------------------------------------------------------------------------------------------------------------------------
def load_state(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    for k,v in (('polls',{}),('players',{}),('weeks',{}),('channel',None),('intro',False)): s.setdefault(k,v)
    for pl in s['players'].values():   # older states kept one running total: it all belongs to the 2026 season
        if 'seasons' not in pl: pl['seasons']={LEGACY_SEASON:{'points':pl.pop('points',0),'picks':pl.pop('picks',0)}}
    return s
def save_state(s, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,indent=1,sort_keys=True))

def find_channel(api, name=CHANNEL_NAME):
    for g in api('GET','/users/@me/guilds'):
        for c in api('GET','/guilds/%s/channels'%g['id']):
            if c.get('type')==0 and (c.get('name')==name or name in (c.get('name') or '') or 'contest' in (c.get('name') or '')): return c['id']
    return None

# --- posting ---------------------------------------------------------------------------------------------------------------------
INTRO=('🏆 **Weekly Pick\'em is live!**\n'
       'Every week I post polls for the most interesting NFL games. **Vote for who you think wins**: one point per correct pick.\n'
       '• Polls close just before kickoff, so vote early. When a poll closes, Discord shows the most-voted team as "winning": that is just the vote, not the game result.\n• Results and the season leaderboard are posted after the last game of the week.\n'
       '• Just for fun: no money, no betting.')

def poll_payload(g, week_label, now):
    a,h=g['away'],g['home']
    when=kickoff(g).astimezone(CENTRAL)
    hrs=max(1,int((kickoff(g)-now).total_seconds()//3600))
    q='🏈 %s: %s @ %s, who wins? (%s %s CT)'%(week_label,a['name'],h['name'],when.strftime('%a'),when.strftime('%-I:%M %p'))
    return {'poll':{'question':{'text':q[:300]},'answers':[{'poll_media':{'text':(a['full'] or a['name'])[:55]}},{'poll_media':{'text':(h['full'] or h['name'])[:55]}}],
                    'duration':min(hrs,768),'allow_multiselect':False,'layout_type':1},'allowed_mentions':{'parse':[]}}

CLOSE_EARLY=(5,20)   # minutes before kickoff a poll should close (Discord poll lengths are whole hours)

def due(g, now):
    """'now' when posting this minute makes the whole-hour poll close 5-20 min before kickoff; 'wait' or 'missed' otherwise."""
    lead=(kickoff(g)-now).total_seconds()/60
    if lead<65: return 'missed'                      # a 1-hour poll would still be open at kickoff
    if CLOSE_EARLY[0]<=lead%60<CLOSE_EARLY[1]: return 'now'
    return 'now' if lead<125 else 'wait'             # last chance: post anyway rather than skip the game

def post_week(api, s, board, now):
    """Start a new week: pick its games and post the announcement. Polls themselves go out via post_due()."""
    wk=board.get('week',{}).get('number'); season=board.get('season',{}).get('year'); stype=board.get('season',{}).get('type')
    if wk is None: return 0
    season=season or nfl_season(now.astimezone(CENTRAL))
    key='%s-%s-%s'%(season,stype,wk)
    if key in s['weeks']: return 0
    chosen=pick_games(games(board),now)
    if not chosen: return 0
    label='Playoffs' if stype==3 else 'Week %s'%wk
    ch=s['channel']
    if not s['intro']: api('POST','/channels/%s/messages'%ch,{'content':INTRO,'allowed_mentions':{'parse':[]}}); s['intro']=True
    api('POST','/channels/%s/messages'%ch,ping({'content':'📋 **%s Pick\'em**: %d games this week. The polls will appear here within the next hour. 👇\n_Polls close a few minutes before kickoff. Discord then labels the most-voted team as the "winner", but that is only the vote. Real results and points are posted after the games._'%(label,len(chosen)),'allowed_mentions':{'parse':[]}}))
    s['weeks'][key]={'label':label,'posted':now.isoformat(),'leaderboard':False,'pending':chosen}
    return 1

def post_due(api, s, now):
    """Post each pending game's poll at a moment when its whole-hour length ends just before kickoff."""
    n=0
    for key,w in s['weeks'].items():
        for g in list(w.get('pending',[])):
            d=due(g,now)
            if d=='wait': continue
            if d=='now':
                m=api('POST','/channels/%s/messages'%s['channel'],poll_payload(g,w['label'],now))
                s['polls'][m['id']]={'week':key,'label':w['label'],'event':g['id'],'answers':{'1':g['away']['abbr'],'2':g['home']['abbr']},
                                     'title':'%s @ %s'%(g['away']['name'],g['home']['name']),'kickoff':g['kickoff'],'scored':False,'winner':None}
                n+=1
            w['pending'].remove(g)           # removed right away, so a later failure can't double-post it
    return n

# --- scoring ----------------------------------------------------------------------------------------------------------------------
def voters(api, ch, msg, answer):
    out=[]; after=None
    while True:
        q='?limit=100'+('&after=%s'%after if after else '')
        users=api('GET','/channels/%s/polls/%s/answers/%s%s'%(ch,msg,answer,q)).get('users',[])
        out+=users
        if len(users)<100: return out
        after=users[-1]['id']

NO_CONTEST=object()   # results_for() value for a game postponed or cancelled: the poll scores no points

def score(api, s, results):
    """Score unscored polls whose game is final. `results` maps ESPN event id -> winner abbreviation (None = tie,
    NO_CONTEST = not played within NO_CONTEST_H hours of kickoff). Points count toward the poll's own season."""
    done=0
    for mid,p in s['polls'].items():
        if p['scored'] or p['event'] not in results: continue
        win=results[p['event']]
        if win is NO_CONTEST: p['winner']=None; p['no_contest']=True; p['scored']=True; done+=1; continue   # nobody gains or loses
        p['winner']=win; season=season_of(p['week'])
        for aid,abbr in p['answers'].items():
            for u in voters(api,s['channel'],mid,aid):
                pl=s['players'].setdefault(u['id'],{'name':u.get('global_name') or u.get('username'),'seasons':{},'weeks':{}})
                pl['name']=u.get('global_name') or u.get('username') or pl['name']
                rec=pl.setdefault('seasons',{}).setdefault(season,{'points':0,'picks':0})
                rec['picks']+=1; wk=pl['weeks'].setdefault(p['week'],0)
                if win and abbr==win: rec['points']+=1; pl['weeks'][p['week']]=wk+1
        p['scored']=True; done+=1
    return done

def results_for(s, fetch_summary, now):
    """Winners for polled games that have finished (looked up per event, so finished weeks still resolve). A game still
    not final NO_CONTEST_H hours after its scheduled kickoff (postponed, suspended, cancelled) gets NO_CONTEST, so one
    such game can't hold up the week's results forever."""
    out={}
    for p in s['polls'].values():
        if p['scored'] or p['event'] in out: continue
        ko=dt.datetime.fromisoformat(p['kickoff'].replace('Z','+00:00'))
        if ko>now-dt.timedelta(hours=3): continue
        stale=ko<=now-dt.timedelta(hours=NO_CONTEST_H)
        try: comp=fetch_summary(p['event'])['header']['competitions'][0]
        except Exception:
            if stale: out[p['event']]=NO_CONTEST
            continue
        if not comp.get('status',{}).get('type',{}).get('completed'):
            if stale: out[p['event']]=NO_CONTEST
            continue
        out[p['event']]=next((t['team']['abbreviation'] for t in comp.get('competitors',[]) if t.get('winner')),None)
    return out

MEDALS=['🥇','🥈','🥉']
def leaderboard(s, key, top=10):
    polls=[p for p in s['polls'].values() if p['week']==key]; label=s['weeks'][key]['label']
    played=[p for p in polls if not p.get('no_contest')]
    lines=['🏆 **%s Pick\'em results**'%label,'']
    for p in polls:
        w=p['winner']
        if p.get('no_contest'): lines.append('• %s: no contest (the game was postponed or not finished within 2 days of kickoff), no points'%p['title'])
        else: lines.append('• %s: %s'%(p['title'],('**%s** won'%w) if w else 'tie, no points'))
    wk=sorted(((pl['weeks'].get(key,0),uid) for uid,pl in s['players'].items() if key in pl['weeks']),reverse=True)
    if wk:
        best=wk[0][0]; champs=[uid for pts,uid in wk if pts==best]
        lines+=['','🎉 Week winner%s: %s with **%d/%d**'%('s' if len(champs)>1 else '',', '.join('<@%s>'%u for u in champs),best,len(played))]
    season=standings(s,season_of(key))[:top]
    if season:
        lines+=['','📊 **%s season leaderboard**'%season_of(key)]
        for i,(uid,pl,rec) in enumerate(season):
            acc=' (%d%%)'%round(100*rec['points']/rec['picks']) if rec['picks'] else ''
            lines.append('%s <@%s>: **%d** pt%s%s'%(MEDALS[i] if i<3 else '%d.'%(i+1),uid,rec['points'],'' if rec['points']==1 else 's',acc))
    else: lines+=['','Nobody voted this week. New polls are coming, so get your picks in!']
    return {'content':'\n'.join(lines)[:2000],'allowed_mentions':{'parse':[]}}

def leaderboard_card(s, key, render=None):
    """(filename, png path) of the results picture (DISCORD_PICK_IMAGES=on), or None. Names are escaped in the card."""
    import cardkit
    if not cardkit.enabled(): return None
    try:
        import cards
        polls=[p for p in s['polls'].values() if p['week']==key and not p.get('no_contest')]; label=s['weeks'][key]['label']
        season=standings(s,season_of(key))[:5]
        rows=[(pl.get('name') or 'Player',rec['points'],round(100*rec['points']/rec['picks']) if rec['picks'] else None) for _,pl,rec in season]
        wk=[pl['weeks'].get(key,0) for pl in s['players'].values() if key in pl['weeks']]
        line='Best this week: %d/%d'%(max(wk),len(polls)) if wk else ''
        name='pickem-%s.png'%key.replace(' ','-')
        path=(render or cardkit.render)(cards.leaderboard_html(label,rows,line),name,720)
        return (name,path) if path else None
    except Exception: return None

def post_leaderboards(api, s):
    n=0
    for key,w in s['weeks'].items():
        polls=[p for p in s['polls'].values() if p['week']==key]
        if w['leaderboard'] or w.get('pending') or not polls or not all(p['scored'] for p in polls): continue
        extra=''
        if REWARDS:
            try:
                import rewards
                if not s.get('guild'): s['guild']=api('GET','/channels/%s'%s['channel'])['guild_id']
                print('rewards:',rewards.apply(api,s,key,s['guild'])); extra=rewards.announce(s,key)
            except Exception as e: print('rewards skipped:',str(e)[:200])   # never blocks the results post
        msg=ping(leaderboard(s,key)); posted=False
        if extra: msg=dict(msg,content=(msg.get('content','')+'\n'+extra)[:2000])
        card=leaderboard_card(s,key)
        if card and hasattr(api,'upload'):
            try: api.upload('/channels/%s/messages'%s['channel'],msg,[card]); posted=True
            except Exception as e: print('leaderboard picture not sent:',str(e)[:160])
        if not posted: api('POST','/channels/%s/messages'%s['channel'],msg)
        w['leaderboard']=True; n+=1
    return n

NO_STATE_WARNING=('No saved standings found (the cache and the contest-data backup are both empty). To avoid posting the '
                  'intro and this week again, no new week is posted. If this really is a brand-new contest, run '
                  '"Prediction contest" once with mode fresh.')

def run(api, now, get_board, get_summary, state_path=STATE_PATH, allow_fresh=False):
    """One scheduled run. With no saved state at all, new weeks (and the intro) are held back until allow_fresh."""
    try: json.loads(Path(state_path).read_text()); missing=False
    except (OSError,ValueError): missing=True
    s=load_state(state_path); rep={'new_week':0,'posted_polls':0,'scored':0,'leaderboards':0,'errors':[],'warnings':[]}
    if allow_fresh: s.pop('no_state',None)
    elif missing: s['no_state']=True   # stays until a run with mode fresh, so the next run doesn't re-post either
    try:
        if not s['channel']: s['channel']=find_channel(api)
        if not s['channel']: rep['errors'].append('channel #%s not found (is the bot in the server and allowed to see it?)'%CHANNEL_NAME); return rep
        rep['scored']=score(api,s,results_for(s,get_summary,now))
        rep['leaderboards']=post_leaderboards(api,s)
        if s.get('no_state'): rep['warnings'].append(NO_STATE_WARNING); print('::warning::'+NO_STATE_WARNING)
        else: rep['new_week']=post_week(api,s,get_board(),now)
        rep['posted_polls']=post_due(api,s,now)
    except Exception as e: rep['errors'].append('%s: %s'%(type(e).__name__,e))
    finally: save_state(s,state_path)
    return rep

def main():
    mode=os.environ.get('MODE','run').strip() or 'run'
    if mode=='probe':
        b=espn('scoreboard'); gs=games(b); now=dt.datetime.now(dt.timezone.utc)
        print('week',b.get('week'),'season',b.get('season')); print('games',len(gs)); print('would post:',[(g['away']['abbr'],g['home']['abbr'],g['spread'],g['kickoff']) for g in pick_games(gs,now)])
        tok=os.environ.get('DISCORD_BOT_TOKEN')
        if tok:
            api=Discord(tok); gl=api('GET','/users/@me/guilds'); print('bot is in servers:',[g.get('name') for g in gl])
            for g in gl: print('text channels:',[c.get('name') for c in api('GET','/guilds/%s/channels'%g['id']) if c.get('type')==0])
            cid=find_channel(api); print('channel id:',cid)
            if cid:
                ch=api('GET','/channels/%s'%cid); me=api('GET','/users/@me'); gid=ch['guild_id']
                roles={r['id']:(r['name'],int(r['permissions'])) for r in api('GET','/guilds/%s/roles'%gid)}
                mem=api('GET','/guilds/%s/members/%s'%(gid,me['id'])); names={'1024':'VIEW','2048':'SEND','16384':'EMBED','65536':'HISTORY','562949953421312':'POLLS'}
                bits=lambda v:[n for b,n in names.items() if int(v)&int(b)]
                print('bot user',me['id'],'roles',[(roles.get(r,('?',0))[0],bits(roles.get(r,('?',0))[1])) for r in mem.get('roles',[])],'@everyone',bits(roles[gid][1]))
                print('category',ch.get('parent_id'))
                for o in ch.get('permission_overwrites',[]):
                    who=roles.get(o['id'],(None,))[0] or ('bot user' if o['id']==me['id'] else 'member '+o['id'])
                    print('overwrite',who,'type',o['type'],'allow',bits(o['allow']),'deny',bits(o['deny']))
        return
    tok=os.environ.get('DISCORD_BOT_TOKEN')
    if not tok: sys.exit('DISCORD_BOT_TOKEN is not set (Settings → Secrets and variables → Actions)')
    rep=run(Discord(tok),dt.datetime.now(dt.timezone.utc),lambda:espn('scoreboard'),lambda eid:espn('summary?event=%s'%eid),allow_fresh=mode=='fresh')
    print(json.dumps(rep))
    if rep['errors']: sys.exit('; '.join(rep['errors']))
if __name__=='__main__': main()
