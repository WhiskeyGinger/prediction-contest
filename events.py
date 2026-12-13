"""Game day events: creates Discord scheduled events for the week's big games (NFL prime time, holiday and playoff
games; college football top-25 matchups) so they show in the server's events banner and members can tap Interested."""
import datetime as dt, json, os, sys
from pathlib import Path
from zoneinfo import ZoneInfo
from contest import Discord, espn as espn_nfl
import urllib.request

ESPN='https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard'
STATE_PATH=Path(os.environ.get('EVENTS_STATE_PATH','.state/events.json'))
CT=ZoneInfo('America/Chicago')   # Central time, daylight saving included (7:20 PM SNF stays 7:20 PM)
LOCATION=os.environ.get('EVENT_LOCATION','#pick-talk')
AHEAD=dt.timedelta(days=8); LENGTH=dt.timedelta(hours=3, minutes=30)

def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (GameDayEvents/1.0)'})
    with urllib.request.urlopen(req,timeout=30) as r: return json.loads(r.read().decode())

def games(board, league):
    out=[]
    stype=(board.get('season') or {}).get('type')
    for e in board.get('events',[]):
        c=(e.get('competitions') or [{}])[0]; t={x.get('homeAway'):x for x in c.get('competitors',[])}
        if 'home' not in t or 'away' not in t: continue
        def team(x):
            tm=x.get('team',{}); r=(x.get('curatedRank') or {}).get('current') or 99
            return {'name':tm.get('shortDisplayName') or tm.get('displayName'),'rank':r}
        st=((c.get('status') or e.get('status') or {}).get('type') or {}).get('state')
        try: ko=dt.datetime.fromisoformat(e['date'].replace('Z','+00:00'))
        except (KeyError,ValueError): continue
        tv=', '.join(n for b in c.get('broadcasts',[]) for n in b.get('names',[]))
        out.append({'id':'%s-%s'%(league,e['id']),'league':league,'kickoff':ko,'state':st,'away':team(t['away']),'home':team(t['home']),'tv':tv,'playoff':stype==3})
    return out

def pick(g):
    """Event name for a game worth an event, else None."""
    a,h=g['away'],g['home']; local=g['kickoff'].astimezone(CT); vs='%s @ %s'%(a['name'],h['name'])
    if g['league']=='nfl':
        if g['playoff']: return '🏆 NFL Playoffs: '+vs
        wd=local.weekday()   # Mon=0 … Sun=6
        if wd==6 and local.hour>=19: return '🏈 Sunday Night Football: '+vs
        if wd==0: return '🏈 Monday Night Football: '+vs
        if wd==3 and local.hour>=19 and not (local.month==11 and 22<=local.day<=28): return '🏈 Thursday Night Football: '+vs
        if wd!=6: return '🏈 %s: %s'%(local.strftime('%A'),vs)       # holiday and Saturday games
        return None
    if g['league']=='ncaaf' and a['rank']<=25 and h['rank']<=25:
        return '🎓 #%d %s @ #%d %s'%(a['rank'],a['name'],h['rank'],h['name'])
    return None

def description(g):
    lines=['📺 '+g['tv'] if g['tv'] else None,
           '🔥 Live alerts and a game thread in #crunch-time',
           '💬 Talk it out in #pick-talk',
           "🗳️ If it's in this week's Pick'em, vote before kickoff" if g['league']=='nfl' else None]
    return '\n'.join(x for x in lines if x)

def payload(g, name):
    return {'name':name[:100],'privacy_level':2,'entity_type':3,'entity_metadata':{'location':LOCATION},
            'scheduled_start_time':g['kickoff'].astimezone(dt.timezone.utc).isoformat(),
            'scheduled_end_time':(g['kickoff']+LENGTH).astimezone(dt.timezone.utc).isoformat(),'description':description(g)[:1000]}

def start_key(t):
    """A start time as a comparable UTC minute ('2026-12-14T01:20'), from a datetime or Discord's ISO text."""
    try:
        if isinstance(t,str): t=dt.datetime.fromisoformat(t.replace('Z','+00:00'))
        return t.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M')
    except (AttributeError,ValueError,TypeError): return None

def run(api, now, boards, state_path=STATE_PATH):
    try: s=json.loads(Path(state_path).read_text())
    except (OSError,ValueError): s={}
    s.setdefault('created',{}); rep={'created':[],'errors':[]}
    gid=s.get('guild') or api('GET','/users/@me/guilds')[0]['id']; s['guild']=gid
    # Discord's own list is the real check: a lost state file (or two runs at once) used to create the same game twice.
    seen=set(); rep['removed']=[]
    try: listed=api('GET','/guilds/%s/scheduled-events'%gid)
    except Exception as e: listed=[]; print('could not list events (copies not checked):',str(e)[:160])
    for e in sorted(listed if isinstance(listed,list) else [],key=lambda e:str(e.get('id'))):
        key=(e.get('name'),start_key(e.get('scheduled_start_time')))
        if key in seen and e.get('entity_type')==3:     # an exact copy (same name, same start): delete the newer one
            try: api('DELETE','/guilds/%s/scheduled-events/%s'%(gid,e['id'])); rep['removed'].append(e.get('name'))
            except Exception as x: rep['errors'].append('remove copy: %s'%str(x)[:160])
        seen.add(key)
    for league,board in boards:
        for g in games(board,league):
            name=pick(g)
            if not name or g['id'] in s['created'] or g['state']!='pre': continue
            if not (now+dt.timedelta(hours=1) < g['kickoff'] <= now+AHEAD): continue
            if (name[:100],start_key(g['kickoff'])) in seen:
                s['created'][g['id']]={'event':None,'at':now.isoformat()}; continue
            try:
                ev=api('POST','/guilds/%s/scheduled-events'%gid,payload(g,name))
                s['created'][g['id']]={'event':ev.get('id'),'at':now.isoformat()}; rep['created'].append(name)
            except Exception as e: rep['errors'].append('%s: %s'%(name,str(e)[:160]))
    cut=(now-dt.timedelta(days=30)).isoformat(); s['created']={k:v for k,v in s['created'].items() if v['at']>=cut}
    Path(state_path).parent.mkdir(parents=True,exist_ok=True); Path(state_path).write_text(json.dumps(s,indent=1))
    return rep

def main():
    tok=os.environ.get('DISCORD_BOT_TOKEN','').strip()
    if not tok: sys.exit('DISCORD_BOT_TOKEN is not set')
    now=dt.datetime.now(dt.timezone.utc)
    boards=[]
    for league,path in (('nfl','football/nfl'),('ncaaf','football/college-football')):
        try: boards.append((league,fetch(ESPN%path)))
        except Exception as e: print('scoreboard error',league,type(e).__name__)
    if os.environ.get('MODE')=='events-probe':
        for league,b in boards:
            for g in games(b,league):
                n=pick(g)
                if n: print('WOULD CREATE',n,g['kickoff'].astimezone(CT).strftime('%a %b %d %I:%M %p'),g['state'])
        return
    rep=run(Discord(tok),now,boards); print(json.dumps(rep,ensure_ascii=False))
    if rep['errors'] and not rep['created']: sys.exit('; '.join(rep['errors'][:3]))
if __name__=='__main__': main()
