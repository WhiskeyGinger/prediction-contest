import unittest, datetime as dt, tempfile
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
        r=C.run(self.api,NOW,lambda:BOARD,lambda e:summaries[e],self.p)
        self.assertEqual((r['posted_polls'],r['errors']),(4,[]))
        self.assertIn('Pick\'em is live',self.api.posts[0]['content']); self.assertIn('Week 14 Pick\'em',self.api.posts[1]['content'])
        poll=self.api.posts[2]['poll']; self.assertTrue(poll['question']['text'].startswith('🏈 Week 14: Chi @ Det, who wins?')); self.assertEqual(poll['answers'][1]['poll_media']['text'],'DET Full')
        self.assertEqual(C.run(self.api,NOW,lambda:BOARD,lambda e:summaries[e],self.p)['posted_polls'],0)   # once per week
        s=C.load_state(self.p); ids=sorted(s['polls'],key=int)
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
    def test_missing_channel(self):
        self.api.__class__=type('A',(FakeAPI,),{'__call__':lambda s,m,p,b=None: [] if p=='/users/@me/guilds' else FakeAPI.__call__(s,m,p,b)})
        self.assertIn('not found',C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p)['errors'][0])

if __name__=='__main__': unittest.main()
