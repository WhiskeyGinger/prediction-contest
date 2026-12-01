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


def _who(name=None):
    """House-style webhook identity (Odds & Ends cast avatar + name)."""
    import cardkit
    return cardkit.identity('clock', name)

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
    m={**_who(),'allowed_mentions':{'parse':[]},'embeds':embeds}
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

# --- live scoreboard: one message, edited in place about once a minute while games are on --------------------------
BOARD_SECONDS=60
MAX_LIVE=12      # live games on the scoreboard (busy NFL Sundays can have 10+ at once); up next and final show 4 each
EMOJI={'nfl':'🏈','ncaaf':'🏈','nba':'🏀'}

def central(t):
    """US Central time without a timezone database (DST: 2nd Sunday of March to 1st Sunday of November)."""
    t=t.astimezone(dt.timezone.utc); y=t.year
    def sunday(m,n):
        d=dt.date(y,m,1); d+=dt.timedelta(days=(6-d.weekday())%7); return d+dt.timedelta(weeks=n-1)
    dst=dt.datetime.combine(sunday(3,2),dt.time(8),dt.timezone.utc)<=t<dt.datetime.combine(sunday(11,1),dt.time(7),dt.timezone.utc)
    return t+dt.timedelta(hours=-5 if dst else -6)

def _clock(t): return central(t).strftime('%I:%M %p').lstrip('0')+' CT'

def _start(g):
    try: return dt.datetime.fromisoformat((g.get('start') or '').replace('Z','+00:00'))
    except ValueError: return None

def board_sections(games, now, per=8):
    """(live, up next, final) as lists of games, in display order."""
    live=sorted([g for g in games if g['state']=='in'],key=lambda g:(-(g['period'] or 0),abs(g['away']['score']-g['home']['score'])))[:per]
    soon=sorted([g for g in games if g['state']=='pre' and _start(g) and now<=_start(g)<=now+dt.timedelta(hours=12)],key=_start)[:per]
    done=sorted([g for g in games if g['final'] and _start(g) and _start(g)>=now-dt.timedelta(hours=12)],key=_start,reverse=True)[:per]
    return live,soon,done

def period_label(g):
    if g['league'] in RULES and g['period']>=RULES[g['league']]['ot']: return ('OT %s'%(g['clock'] or '')).strip()
    return ('Q%d %s'%(g['period'],g['clock'] or '')).strip()

def board_picture(games, now, render=None):
    """(filename, path) of the scoreboard picture, or None (images off, no Chrome, or render failed)."""
    import cardkit
    if not cardkit.enabled(): return None
    import cards
    live,soon,done=board_sections(games,now,MAX_LIVE)
    secs=[('LIVE NOW',[(g,period_label(g)+(' · '+g['tv'] if g.get('tv') else ''),bool(checks(g,RULES[g['league']],{}))) for g in live]),
          ('UP NEXT',[(g,_clock(_start(g))+(' · '+g['tv'] if g.get('tv') else ''),False) for g in soon[:4]]),
          ('FINAL',[(g,'Final'+(' · OT' if g['period']>=RULES[g['league']]['ot'] else ''),False) for g in done[:4]])]
    leagues=' · '.join({'nfl':'NFL','ncaaf':'Top-25 college football','nba':'NBA'}.get(l,l.upper()) for l in LEAGUES)
    page,height=cards.live_board_html(secs,_clock(now),leagues)
    name='scoreboard-%s.png'%now.strftime('%H%M%S')        # a fresh name each time, so Discord never shows a cached picture
    path=(render or cardkit.render)(page,name,height)
    return (name,path) if path else None

def board_lines(games, now, per=MAX_LIVE):
    """(live, up next, final) lines for the scoreboard. Live: latest and closest first; up next: next 12 hours; final:
    games that started in the last 12 hours."""
    live=[g for g in games if g['state']=='in']
    live.sort(key=lambda g:(-(g['period'] or 0),abs(g['away']['score']-g['home']['score'])))
    def per_label(g):
        if g['league'] in RULES and g['period']>=RULES[g['league']]['ot']: return 'OT %s'%(g['clock'] or '')
        return 'Q%d %s'%(g['period'],g['clock'] or '')
    L=[]
    for g in live[:per]:
        hot=' 🔥' if checks(g,RULES[g['league']],{}) else ''
        L.append('%s **%s %d @ %s %d** · %s%s%s'%(EMOJI.get(g['league'],'🏟️'),g['away']['name'],g['away']['score'],g['home']['name'],g['home']['score'],
                 per_label(g).strip(),' · '+g['tv'] if g.get('tv') else '',hot))
    soon=[g for g in games if g['state']=='pre' and _start(g) and now<=_start(g)<=now+dt.timedelta(hours=12)]
    U=['%s %s @ %s · %s%s'%(EMOJI.get(g['league'],'🏟️'),g['away']['name'],g['home']['name'],_clock(_start(g)),' · '+g['tv'] if g.get('tv') else '')
       for g in sorted(soon,key=_start)[:per]]
    done=[g for g in games if g['final'] and _start(g) and _start(g)>=now-dt.timedelta(hours=12)]
    F=[]
    for g in sorted(done,key=_start,reverse=True)[:per]:
        a,h=g['away'],g['home']; w='away' if a['score']>h['score'] else 'home' if h['score']>a['score'] else None
        fmt=lambda t,side:('**%s %d**' if w==side else '%s %d')%(t['name'],t['score'])
        F.append('%s %s @ %s'%(EMOJI.get(g['league'],'🏟️'),fmt(a,'away'),fmt(h,'home')))
    return L,U,F

ESPN_PAGES={'nfl':('NFL live','https://www.espn.com/nfl/scoreboard'),'ncaaf':('College live','https://www.espn.com/college-football/scoreboard'),
            'nba':('NBA live','https://www.espn.com/nba/scoreboard')}

def board_buttons():
    """Link buttons to ESPN's live scoreboards (instant scores between our once-a-minute updates)."""
    b=[{'type':2,'style':5,'label':ESPN_PAGES[l][0],'url':ESPN_PAGES[l][1]} for l in LEAGUES if l in ESPN_PAGES]
    return [{'type':1,'components':b[:5]}] if b else []

def board_message(games, now):
    L,U,F=board_lines(games,now)
    def field(name,lines,empty):
        v='\n'.join(lines) or empty
        while len(v)>1024: lines=lines[:-1]; v='\n'.join(lines)+'\n…'
        return {'name':name,'value':v,'inline':False}
    leagues=' · '.join({'nfl':'NFL','ncaaf':'Top-25 college football','nba':'NBA'}.get(l,l.upper()) for l in LEAGUES)
    return {**_who('Live Scoreboard'),'allowed_mentions':{'parse':[]},'embeds':[{'title':'📺 Live scoreboard','color':3066993,
            'description':'%s. Updates about every minute while games are on. 🔥 = close late.'%leagues,
            'fields':[field('🔴 Live now',L,'No games live right now.'),field('⏰ Up next (CT)',U,'Nothing else scheduled in the next 12 hours.'),
                      field('🏁 Final',F,'No finished games yet today.')],
            'footer':{'text':'Updated %s · scores from ESPN'%_clock(now)},'timestamp':now.isoformat()}]}

def _http(method, url, payload, files=None, opener=urllib.request.urlopen):
    if files:
        import cardkit
        data,ctype=cardkit.multipart(payload,files)
    else: data,ctype=json.dumps(payload).encode(),'application/json'
    req=urllib.request.Request(url,data=data,headers={'Content-Type':ctype,'User-Agent':'CrunchTimeAlerts/1.0'},method=method)
    try:
        with opener(req,timeout=20) as r:
            body=r.read() or b'{}'
            return 200<=r.status<300, json.loads(body)
    except urllib.error.HTTPError as e: return False,{'error':'http_%d'%e.code}
    except (urllib.error.URLError,TimeoutError,ValueError,OSError): return False,{'error':'connection_error'}

def update_board(s, now, games, hook, http=None, force=False, picture=None):
    """Edit the saved scoreboard message (at most once a minute, only when it changed); post a new one if there is none,
    the webhook changed, or the edit fails (e.g. the message was deleted). Never pings. Returns what happened."""
    import hashlib
    http=http or _http
    b=s.setdefault('board',{}); msg=board_message(games,now)
    import cardkit
    want_pic=picture is not None or cardkit.enabled()
    fp=hashlib.sha256(json.dumps(msg['embeds'][0]['fields'],sort_keys=True).encode()).hexdigest()[:16]
    hk=hashlib.sha256(hook.encode()).hexdigest()[:16]
    last=b.get('last')
    if not force and last:
        try:
            if (now-dt.datetime.fromisoformat(last)).total_seconds()<BOARD_SECONDS: return 'too_soon'
        except ValueError: pass
    same=b.get('hook')==hk and b.get('id')
    upgrade=want_pic and not b.get('pic')            # last one went out as text: redraw it as a picture
    if same and b.get('content')==fp and not force and not upgrade: return 'unchanged'   # mode 'board' (force) always redraws
    base,_,q=hook.partition('?')
    buttons=board_buttons()
    def call(method,url,payload,files=None):
        """Try with the ESPN link buttons; if Discord refuses buttons for this webhook, send without them."""
        if buttons:
            ok,body=http(method,url+('&' if '?' in url else '?')+'with_components=true',dict(payload,components=buttons),files)
            if ok: return ok,body
        return http(method,url,payload,files)
    files=None
    try: pic=(picture or board_picture)(games,now)
    except Exception: pic=None
    if pic:                                          # the picture replaces the text lists; text stays as the fallback
        pmsg=dict(msg,embeds=[dict(msg['embeds'][0],image={'url':'attachment://'+pic[0]},fields=[])]); files=[pic]
    if same:
        ok=False; sent_pic=False
        if files: ok,_=call('PATCH',base.rstrip('/')+'/messages/'+str(b['id'])+('?'+q if q else ''),pmsg,files)
        sent_pic=ok
        if not ok: ok,_=call('PATCH',base.rstrip('/')+'/messages/'+str(b['id'])+('?'+q if q else ''),dict(msg,attachments=[]))
        if ok: b.update(content=fp,last=now.isoformat(),pic=sent_pic); return 'edited'
    ok,body=False,{}; sent_pic=False
    if files: ok,body=call('POST',hook+('&' if '?' in hook else '?')+'wait=true',pmsg,files)
    sent_pic=bool(ok and body.get('id'))
    if not (ok and body.get('id')): ok,body=call('POST',hook+('&' if '?' in hook else '?')+'wait=true',msg)
    if ok and body.get('id'): s['board']={'id':body['id'],'hook':hk,'content':fp,'last':now.isoformat(),'pic':sent_pic}; return 'posted'
    return 'failed'

def load_state(path=STATE_PATH):
    try: s=json.loads(Path(path).read_text())
    except (OSError,ValueError): s={}
    s.setdefault('sent',{}); s.setdefault('spreads',{}); s.setdefault('threads',{}); s.setdefault('board',{}); return s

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

def tick(s, now, get, send, hook, bot=None, board_hook=None, http=None):
    """One poll of every league. Returns (number of alerts sent, whether anything is live or starting soon).
    With board_hook, also keeps the live scoreboard message up to date."""
    sent=0; busy=False; seen=[]
    for lg in LEAGUES:
        rules=RULES[lg]
        try: gs=parse(get(ESPN%rules['path']),lg)
        except Exception as e: print('scoreboard error',lg,type(e).__name__); busy=True; continue
        seen+=gs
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
    if board_hook and seen:
        try: r=update_board(s,now,seen,board_hook,http)
        except Exception as e: r='error_'+type(e).__name__
        if r in ('posted','failed') or r.startswith('error'): print('scoreboard:',r)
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
    if mode=='board':   # post or refresh the 📺 live scoreboard once, with today's real games (no alerts)
        bh=os.environ.get('SCOREBOARD_WEBHOOK_URL','').strip()
        if not bh: sys.exit('SCOREBOARD_WEBHOOK_URL secret is not set')
        s=load_state(); now=dt.datetime.now(dt.timezone.utc); games=[]
        for lg in LEAGUES:
            try: games+=parse(fetch(ESPN%RULES[lg]['path']),lg)
            except Exception as e: print('scoreboard error',lg,type(e).__name__)
        r=update_board(s,now,games,bh,force=True); save_state(s,now); print('scoreboard:',r); sys.exit(0 if r in ('posted','edited','unchanged') else 1)
    s=load_state(); start=time.time(); total=0
    board_hook=os.environ.get('SCOREBOARD_WEBHOOK_URL','').strip() or None   # 📺 live scoreboard channel (off when not set)
    tok=os.environ.get('DISCORD_BOT_TOKEN','').strip(); bot=None
    if tok:
        from contest import Discord
        bot=Discord(tok)
    try:
        while True:
            now=dt.datetime.now(dt.timezone.utc); n,busy=tick(s,now,fetch,deliver,hook,bot,board_hook); total+=n
            if not busy: print('nothing live or starting soon; exiting'); break
            if (time.time()-start)/60>=MAX_MINUTES: print('time limit; the next scheduled run continues'); break
            save_state(s,now); time.sleep(POLL_SECONDS)
    finally: save_state(s,dt.datetime.now(dt.timezone.utc))
    print(json.dumps({'alerts_sent':total,'minutes':round((time.time()-start)/60,1)}))
if __name__=='__main__': main()
