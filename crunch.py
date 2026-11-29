"""Crunch-time alerts: pings Discord when a live game gets close late, goes to overtime, or an underdog leads in the 4th.

Started hourly on game days; if nothing is live or about to start it exits in seconds, otherwise it polls ESPN's public
scoreboard every 30 seconds until the day's games are over (bounded below GitHub's 6-hour job limit).
"""
import datetime as dt, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path

ESPN='https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard'
STATE_PATH=Path(os.environ.get('STATE_PATH','.state/crunch.json'))
LEAGUES=[x.strip() for x in os.environ.get('LEAGUES','nfl,ncaaf,nba').split(',') if x.strip()]
PING_ROLE_ID=os.environ.get('PING_ROLE_ID','').strip()
POLL_SECONDS=30
MAX_MINUTES=int(os.environ.get('MAX_MINUTES','345') or 345)
SOON=dt.timedelta(minutes=75)   # keep watching if a game starts within this

# league: path, period that counts as "last", clock limit (s), max margin, label for periods, overtime period
LABEL={'nfl':'🏈 NFL','ncaaf':'🎓 College football','nba':'🏀 NBA'}
RULES={'nfl':{'path':'football/nfl','last':4,'clock':300,'margin':8,'period':'Q','ot':5,'upset_spread':6.5},
       'ncaaf':{'path':'football/college-football','last':4,'clock':300,'margin':8,'period':'Q','ot':5,'upset_spread':10},
       'nba':{'path':'basketball/nba','last':4,'clock':180,'margin':5,'period':'Q','ot':5,'upset_spread':8}}

def fetch(url, opener=urllib.request.urlopen):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (CrunchTimeAlerts/1.0)'})
    with opener(req,timeout=20) as r: return json.loads(r.read().decode())

def seconds(clock):
    m=re.match(r'^(\d+):(\d+)',clock or '')
    if m: return int(m.group(1))*60+int(m.group(2))
    try: return int(float(clock))
    except (TypeError,ValueError): return None

def parse(board, league):
    out=[]
    for e in board.get('events',[]):
        c=(e.get('competitions') or [{}])[0]; t={x.get('homeAway'):x for x in c.get('competitors',[])}
        if 'home' not in t or 'away' not in t: continue
        st=(c.get('status') or e.get('status') or {}); ty=st.get('type',{})
        def team(x):
            tm=x.get('team',{}); rank=(x.get('curatedRank') or {}).get('current') or 99
            name=tm.get('shortDisplayName') or tm.get('name') or tm.get('abbreviation')
            if league=='ncaaf' and rank<=25: name='#%d %s'%(rank,name)
            return {'id':str(tm.get('id')),'abbr':tm.get('abbreviation'),'name':name,'score':int(x.get('score') or 0),'rank':rank,'color':tm.get('color')}
        odds=(c.get('odds') or [{}])[0]; fav=None; spread=None
        try:
            spread=abs(float(odds.get('spread'))); det=odds.get('details') or ''   # e.g. "DET -3.5"
            fav=det.split()[0] if det and det!='EVEN' else None
        except (TypeError,ValueError,IndexError): pass
        bc=[n for b in c.get('broadcasts',[]) for n in b.get('names',[])]
        sit=c.get('situation') or {}
        if league=='ncaaf' and min(team(t['away'])['rank'],team(t['home'])['rank'])>25: continue   # college: games with a top-25 team only
        out.append({'id':str(e['id']),'league':league,'state':ty.get('state'),'final':bool(ty.get('completed')),'period':st.get('period') or 0,
                    'clock':st.get('displayClock'),'secs':seconds(st.get('displayClock')),'start':e.get('date'),'away':team(t['away']),'home':team(t['home']),
                    'fav':fav,'spread':spread,'tv':', '.join(bc[:2]),'poss':str(sit.get('possession') or ''),'down':sit.get('downDistanceText') or ''})
    return out

def checks(g, rules, spreads):
    """Alert keys this game qualifies for right now."""
    if g['state']!='in': return []
    margin=abs(g['away']['score']-g['home']['score']); keys=[]
    if g['period']>=rules['ot']: keys.append('ot')
    elif g['period']==rules['last'] and g['secs'] is not None and g['secs']<=rules['clock'] and margin<=rules['margin']: keys.append('crunch')
    pre=spreads.get(g['id'])
    if pre and g['period']>=rules['last'] and pre['spread']>=rules['upset_spread']:
        dog=g['home'] if pre['fav']==g['away']['abbr'] else g['away'] if pre['fav']==g['home']['abbr'] else None
        other=g['away'] if dog is g['home'] else g['home']
        if dog and dog['score']>other['score']: keys.append('upset')
    return keys

def scoreline(g): return '%s %d @ %s %d'%(g['away']['name'],g['away']['score'],g['home']['name'],g['home']['score'])

def message(g, kind, spreads):
    per=('OT' if g['period']>=RULES[g['league']]['ot'] else 'Q%d'%g['period'])
    lines=['%s · %s · %s left'%(LABEL.get(g['league'],g['league'].upper()),per if per!='Q4' else '4th quarter',g['clock'])]
    poss=next((t['name'] for t in (g['away'],g['home']) if t['id']==g.get('poss')),None)
    if poss and g['league']!='nba': lines.append('🏈 %s ball%s'%(poss,' · '+g['down'] if g.get('down') else ''))
    if g['tv']: lines.append('📺 '+g['tv'])
    title={'crunch':'🔥 CRUNCH TIME','ot':'⏱️ OVERTIME','upset':'😱 UPSET WATCH'}[kind]
    if kind=='upset':
        pre=spreads[g['id']]; lines.insert(0,'%s were %.1f-point favorites'%(pre['fav'],pre['spread']))
    return {'title':'%s · %s'%(title,scoreline(g)),'description':'\n'.join(lines),'color':{'crunch':15105570,'ot':10181046,'upset':15844367}[kind]}

def final_message(g):
    a,h=g['away'],g['home']; w=a if a['score']>h['score'] else h if h['score']>a['score'] else None
    return {'title':'🏁 FINAL · %s'%scoreline(g),'description':'%s · %s'%(LABEL.get(g['league'],''),('**%s** win'%w['name']) if w else 'Tie game'),'color':9807270}

def with_card(p, g, kind):
    """Attach an Odds & Ends scoreboard picture to the alert (DISCORD_PICK_IMAGES=on). deliver() renders it;
    if that fails the alert goes out exactly as before."""
    import cardkit
    if not cardkit.enabled(): return p
    try:
        import cards
        if kind=='final': status='Final'+(' · OT' if g['period']>=RULES[g['league']]['ot'] else '')
        else:
            per='Overtime' if g['period']>=RULES[g['league']]['ot'] else ('4th quarter' if g['period']==4 else 'Q%d'%g['period'])
            status='%s · %s left'%(per,g['clock'])
        return dict(p,_card=(cards.scoreboard_html(g,kind,status),'crunch-%s-%s.png'%(g['id'],kind)))
    except Exception: return p

def payload(embeds, ping=True):
    m={'username':'Crunch Time','allowed_mentions':{'parse':[]},'embeds':embeds}
    if ping and PING_ROLE_ID.isdigit(): m['content']='<@&%s>'%PING_ROLE_ID; m['allowed_mentions']={'parse':[],'roles':[PING_ROLE_ID]}
    return m

def deliver(hook, p, opener=urllib.request.urlopen, sleep=time.sleep, render=None):
    """POST an alert; returns the created message (dict) or False. A '_card' (html, filename) is rendered and attached
    as the embed's image; if rendering or the upload fails, the plain alert is sent instead."""
    card=p.get('_card'); p={k:v for k,v in p.items() if k!='_card'}
    if card:
        import cardkit
        path=(render or cardkit.render)(card[0],card[1])
        if path:
            es=[dict(e) for e in p.get('embeds',[])]
            if es: es[0]['image']={'url':'attachment://'+card[1]}
            r=_post(hook,dict(p,embeds=es),opener,sleep,files=[(card[1],path)])
            if r: return r
    return _post(hook,p,opener,sleep)

def _post(hook, p, opener=urllib.request.urlopen, sleep=time.sleep, files=None):
    url=hook+('&' if '?' in hook else '?')+'wait=true'
    if files:
        import cardkit
        data,ctype=cardkit.multipart(p,files)
    else: data,ctype=json.dumps(p).encode(),'application/json'
    for a in range(3):
        try:
            req=urllib.request.Request(url,data=data,headers={'Content-Type':ctype,'User-Agent':'CrunchTimeAlerts/1.0'},method='POST')
            with opener(req,timeout=20) as r:
                if not 200<=r.status<300: return False
                try: return json.loads(r.read() or b'{}') or True
                except ValueError: return True
        except urllib.error.HTTPError as e:
            if e.code==429: sleep(2); continue
            if e.code<500: return False
        except (urllib.error.URLError,TimeoutError): pass
        sleep(2**a)
    return False

def load_state(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    s.setdefault('sent',{}); s.setdefault('spreads',{}); s.setdefault('threads',{}); return s

def save_state(s, now, path=STATE_PATH):
    cut=(now-dt.timedelta(days=4)).isoformat()
    s['sent']={k:v for k,v in s['sent'].items() if v>=cut}; s['spreads']={k:v for k,v in s['spreads'].items() if v.get('at','')>=cut}
    s['threads']={k:v for k,v in s.get('threads',{}).items() if v.get('at','')>=cut}
    Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(s,indent=1,sort_keys=True))

def open_thread(bot, msg, g):
    """Start a live-chat thread under an alert. Archives after an hour without messages."""
    if not bot or not isinstance(msg,dict) or not msg.get('id') or not msg.get('channel_id'): return None
    name='%s @ %s: live chat'%(g['away']['name'],g['home']['name'])
    try:
        t=bot('POST','/channels/%s/messages/%s/threads'%(msg['channel_id'],msg['id']),{'name':name[:100],'auto_archive_duration':60})
        return t.get('id')
    except Exception as e: print('thread not created:',str(e)[:200]); return None

def tick(s, now, get, send, hook, bot=None):
    """One poll of every league. Returns (number of alerts sent, whether anything is live or starting soon)."""
    sent=0; busy=False
    for lg in LEAGUES:
        rules=RULES[lg]
        try: gs=parse(get(ESPN%rules['path']),lg)
        except Exception as e: print('scoreboard error',lg,type(e).__name__); busy=True; continue
        for g in gs:
            if g['state']=='pre' and g['spread'] is not None and g['fav']: s['spreads'][g['id']]={'fav':g['fav'],'spread':g['spread'],'at':now.isoformat()}
            if g['state']=='in': busy=True
            if g['state']=='pre' and g['start']:
                try:
                    if dt.datetime.fromisoformat(g['start'].replace('Z','+00:00'))-now<=SOON: busy=True
                except ValueError: pass
            new=[k for k in checks(g,rules,s['spreads']) if '%s:%s'%(g['id'],k) not in s['sent']]
            for k in new:
                r=send(hook,with_card(payload([message(g,k,s['spreads'])]),g,k))
                if r:
                    s['sent']['%s:%s'%(g['id'],k)]=now.isoformat(); sent+=1
                    if g['id'] not in s['threads']:
                        tid=open_thread(bot,r,g)
                        if tid: s['threads'][g['id']]={'id':tid,'at':now.isoformat()}
                    if k=='ot': s['sent']['%s:crunch'%g['id']]=now.isoformat()   # OT implies crunch; never alert crunch after OT
            alerted=any(key.startswith(g['id']+':') and not key.endswith(':final') for key in s['sent'])
            if g['final'] and alerted and '%s:final'%g['id'] not in s['sent']:
                if send(hook,with_card(payload([final_message(g)],ping=False),g,'final')):
                    s['sent']['%s:final'%g['id']]=now.isoformat(); sent+=1
                    th=s['threads'].get(g['id'])
                    if th and bot:   # final score inside the thread too
                        try: bot('POST','/channels/%s/messages'%th['id'],{'embeds':[final_message(g)],'allowed_mentions':{'parse':[]}})
                        except Exception as e: print('thread final not posted:',str(e)[:120])
    return sent,busy

def main():
    mode=os.environ.get('MODE','run')
    if mode=='probe':
        for lg in LEAGUES:
            gs=parse(fetch(ESPN%RULES[lg]['path']),lg)
            for g in gs: print(lg,g['state'],g['period'],g['clock'],scoreline(g),'fav',g['fav'],g['spread'],'tv',g['tv'],'poss',g['poss'],g['down'])
        return
    hook=os.environ.get('DISCORD_WEBHOOK_URL')
    if not hook: sys.exit('CRUNCH_WEBHOOK_URL secret is not set')
    if mode=='sample':
        g={'id':'0','league':'nfl','state':'in','period':4,'clock':'3:12','secs':192,'away':{'id':'1','name':'Bears','score':20},'home':{'id':'2','name':'Lions','score':23},'tv':'FOX','poss':'1','down':'2nd & 6 at DET 41'}
        g['league']='nfl'; g['away'].update(abbr='CHI',color='0B162A'); g['home'].update(abbr='DET',color='0076B6')
        p=with_card(payload([message(g,'crunch',{})]),g,'crunch'); p['content']=(p.get('content','')+' 🧪 **Sample alert** with a made-up game.').strip()
        r=deliver(hook,p); tok=os.environ.get('DISCORD_BOT_TOKEN','').strip()
        if r and tok:
            from contest import Discord
            print('thread:',open_thread(Discord(tok),r,g))
        sys.exit(0 if r else 1)
    s=load_state(); start=time.time(); total=0
    tok=os.environ.get('DISCORD_BOT_TOKEN','').strip(); bot=None
    if tok:
        from contest import Discord
        bot=Discord(tok)
    try:
        while True:
            now=dt.datetime.now(dt.timezone.utc); n,busy=tick(s,now,fetch,deliver,hook,bot); total+=n
            if not busy: print('nothing live or starting soon; exiting'); break
            if (time.time()-start)/60>=MAX_MINUTES: print('time limit; the next scheduled run continues'); break
            save_state(s,now); time.sleep(POLL_SECONDS)
    finally: save_state(s,dt.datetime.now(dt.timezone.utc))
    print(json.dumps({'alerts_sent':total,'minutes':round((time.time()-start)/60,1)}))
if __name__=='__main__': main()
