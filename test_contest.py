import unittest, datetime as dt, tempfile
import contest as _c; _c.REWARDS=False   # rewards roles are tested in test_rewards.py
from pathlib import Path
import contest as C

NOW=dt.datetime(2026,12,2,16,0,tzinfo=dt.timezone.utc)
def ev(i,away,home,when,spread,state='pre',winner=None):
    comp=lambda ab,ha,w:{'homeAway':ha,'winner':w,'team':{'abbreviation':ab,'shortDisplayName':ab.title(),'displayName':ab+' Full'}}
    return {'id':i,'date':when,'competitions':[{'competitors':[comp(away,'away',winner==away),comp(home,'home',winner==home)],
            'odds':[{'spread':spread}],'status':{'type':{'state':state,'completed':state=='post'}}}]}
BOARD={'week':{'number':14},'season':{'year':2026,'type':2},'events':[
    ev('1','CHI','DET','2026-12-04T01:15Z',-3.5),ev('2','NYJ','BUF','2026-12-07T18:00Z',-10),ev('3','KC','LV','2026-12-07T21:25Z',7),
    ev('4','GB','MIN','2026-12-02T17:00Z',-1,'in'),ev('5','DAL','PHI','2026-12-08T01:20Z',-1.5)]}

class FakeAPI:
    def __init__(self): self.posts=[]; self.votes={}; self.n=100
    def __call__(self, method, path, body=None):
        if path=='/users/@me/guilds': return [{'id':'g1'}]
        if path=='/guilds/g1/channels': return [{'id':'c0','name':'general-chat','type':0},{'id':'c9','name':'prediction-contest','type':0}]
        if method=='POST': self.n+=1; self.posts.append(body); return {'id':str(self.n)}
        if '/polls/' in path:
            _,_,ch,_,msg,_,ans=path.split('?')[0].split('/'); return {'users':self.votes.get((msg,ans),[])}
        raise AssertionError(path)

class Contest(unittest.TestCase):
    def setUp(self): self.d=tempfile.TemporaryDirectory(); self.p=Path(self.d.name,'s.json'); self.api=FakeAPI()
    def tearDown(self): self.d.cleanup()
    def test_games_and_pick(self):
        gs=C.games(BOARD); self.assertEqual(gs[0]['away']['abbr'],'CHI'); self.assertEqual(gs[0]['spread'],3.5)
        picked=[g['id'] for g in C.pick_games(gs,NOW,n=3)]; self.assertEqual(picked,['1','3','5'])   # closest spreads, in-progress game excluded, kickoff order
    def test_full_week(self):
        summaries={}
        total=0
        for step in range(9):                                  # a run every 15 minutes for two hours
            t=NOW+dt.timedelta(minutes=15*step)
            r=C.run(self.api,t,lambda:BOARD,lambda e:summaries[e],self.p); self.assertEqual(r['errors'],[]); total+=r['posted_polls']
        self.assertEqual(total,4)
        self.assertIn('Pick\'em is live',self.api.posts[0]['content']); self.assertIn('Week 14 Pick\'em',self.api.posts[1]['content'])
        polls=[p for p in self.api.posts if 'poll' in p]; self.assertEqual(len(polls),4)
        s=C.load_state(self.p)
        chi=next(b for b in polls if 'Chi @ Det' in b['poll']['question']['text']); self.assertEqual(chi['poll']['answers'][1]['poll_media']['text'],'DET Full')
        s=C.load_state(self.p); by_event={p['event']:m for m,p in s['polls'].items()}; ids=[by_event[e] for e in ('1','2','3','5')]
        u=lambda i,n:{'id':i,'username':n}
        self.api.votes={(ids[0],'2'):[u('a','amy'),u('b','bo')],(ids[0],'1'):[u('c','cy')],(ids[1],'1'):[u('a','amy')],(ids[1],'2'):[u('b','bo')]}
        for i,p in enumerate(ids):
            ev_id=s['polls'][p]['event']; win={'1':'DET','2':'BUF','3':'KC','5':None}[ev_id]
            summaries[ev_id]={'header':{'competitions':[{'status':{'type':{'completed':True}},'competitors':[{'winner':True,'team':{'abbreviation':win}}] if win else []}]}}
        later=dt.datetime(2026,12,9,16,0,tzinfo=dt.timezone.utc)
        orig=C.dt.datetime
        r=C.run(self.api,later,lambda:{'week':{'number':14},'season':{'year':2026,'type':2},'events':[]},lambda e:summaries[e],self.p)
        self.assertEqual((r['scored'],r['leaderboards']),(4,1))
        board=self.api.posts[-1]['content']; self.assertIn('🎉 Week winner: <@b> with **2/4**',board); self.assertIn('🥇 <@b>: **2** pts (100%)',board); self.assertIn('🥈 <@a>: **1** pt (50%)',board); self.assertIn('tie, no points',board)
        self.assertEqual(self.api.posts[-1]['allowed_mentions'],{'parse':[]})
        self.assertEqual(C.run(self.api,later,lambda:{'events':[]},lambda e:summaries[e],self.p)['leaderboards'],0)
    def test_due_timing(self):
        g={'kickoff':'2026-12-07T18:00Z'}
        at=lambda h,m: C.due(g,dt.datetime(2026,12,7,18,0,tzinfo=dt.timezone.utc)-dt.timedelta(hours=h,minutes=m))
        self.assertEqual((at(5,10),at(5,30),at(5,4)),('now','wait','wait'))
        self.assertEqual((at(1,50),at(1,4),at(0,30)),('now','missed','missed'))   # last-chance post, then too late
        for h,m in ((3,7),(10,19),(40,5)):
            now=dt.datetime(2026,12,7,18,0,tzinfo=dt.timezone.utc)-dt.timedelta(hours=h,minutes=m)
            gg={'kickoff':'2026-12-07T18:00Z','away':{'name':'A','full':'A'},'home':{'name':'B','full':'B'}}
            self.assertEqual(C.poll_payload(gg,'Week 1',now)['poll']['duration'],h)   # closes m minutes before kickoff
    def test_missing_channel(self):
        self.api.__class__=type('A',(FakeAPI,),{'__call__':lambda s,m,p,b=None: [] if p=='/users/@me/guilds' else FakeAPI.__call__(s,m,p,b)})
        self.assertIn('not found',C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p)['errors'][0])

if __name__=='__main__': unittest.main()
