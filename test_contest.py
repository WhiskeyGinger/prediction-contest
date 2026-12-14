import unittest, datetime as dt, tempfile, io, contextlib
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
            r=C.run(self.api,t,lambda:BOARD,lambda e:summaries[e],self.p,allow_fresh=True); self.assertEqual(r['errors'],[]); total+=r['posted_polls']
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
    def test_kickoff_time_follows_daylight_saving(self):
        q=lambda ko,now:C.poll_payload({'kickoff':ko,'away':{'name':'Sea','full':'S'},'home':{'name':'Sf','full':'F'}},'Week 2',now)['poll']['question']['text']
        self.assertIn('(Sun 7:20 PM CT)',q('2026-09-14T00:20Z',dt.datetime(2026,9,13,12,0,tzinfo=dt.timezone.utc)))   # September: CDT, UTC-5
        self.assertIn('(Sun 7:20 PM CT)',q('2026-12-07T01:20Z',dt.datetime(2026,12,6,12,0,tzinfo=dt.timezone.utc)))   # December: CST, UTC-6
    def test_nfl_season(self):
        d=lambda y,m:dt.datetime(y,m,15,tzinfo=dt.timezone.utc)
        self.assertEqual([C.nfl_season(d(2026,9)),C.nfl_season(d(2027,1)),C.nfl_season(d(2027,2)),C.nfl_season(d(2027,9))],['2026','2026','2026','2027'])
        self.assertEqual(C.season_of('2026-3-1'),'2026')
    def test_old_standings_move_into_2026_and_new_season_starts_clean(self):
        self.p.write_text('{"players":{"a":{"name":"amy","points":5,"picks":8,"weeks":{"2026-2-13":2}}},"weeks":{},"polls":{}}')
        s=C.load_state(self.p); self.assertEqual(s['players']['a']['seasons'],{'2026':{'points':5,'picks':8}}); self.assertNotIn('points',s['players']['a'])
        s['channel']='c9'; s['weeks']['2027-2-1']={'label':'Week 1','posted':'x','leaderboard':False}
        s['polls']['m1']={'week':'2027-2-1','event':'e1','answers':{'1':'CHI','2':'DET'},'title':'Chi @ Det','kickoff':'2027-09-10T00:20Z','scored':False,'winner':None}
        self.api.votes={('m1','2'):[{'id':'b','username':'bo'}],('m1','1'):[{'id':'a','username':'amy'}]}
        self.assertEqual(C.score(self.api,s,{'e1':'DET'}),1)
        self.assertEqual(s['players']['b']['seasons'],{'2027':{'points':1,'picks':1}})
        self.assertEqual(s['players']['a']['seasons'],{'2026':{'points':5,'picks':8},'2027':{'points':0,'picks':1}})
        board=C.leaderboard(s,'2027-2-1')['content']
        self.assertIn('2027 season leaderboard',board); self.assertIn('🥇 <@b>: **1** pt (100%)',board); self.assertIn('🥈 <@a>: **0** pts (0%)',board)
        self.assertNotIn('**5**',board)                                     # last season's points stay out
    def test_postponed_game_is_no_contest_after_48_hours(self):
        s=C.load_state(self.p); s['channel']='c9'; key='2026-2-14'
        s['weeks'][key]={'label':'Week 14','posted':'x','leaderboard':False,'pending':[]}
        for m,e,ko in (('m1','e1','2026-12-04T01:15Z'),('m2','e2','2026-12-07T18:00Z')):
            s['polls'][m]={'week':key,'event':e,'answers':{'1':'CHI','2':'DET'},'title':'Game '+e,'kickoff':ko,'scored':False,'winner':None}
        self.api.votes={('m1','2'):[{'id':'a','username':'amy'}],('m2','1'):[{'id':'a','username':'amy'}]}
        final={'header':{'competitions':[{'status':{'type':{'completed':True}},'competitors':[{'winner':True,'team':{'abbreviation':'DET'}}]}]}}
        postponed={'header':{'competitions':[{'status':{'type':{'completed':False,'state':'pre'}},'competitors':[]}]}}
        summ=lambda e:final if e=='e1' else postponed
        at=lambda h:dt.datetime(2026,12,7,18,0,tzinfo=dt.timezone.utc)+dt.timedelta(hours=h)
        self.assertEqual(C.score(self.api,s,C.results_for(s,summ,at(47))),1); self.assertEqual(C.post_leaderboards(self.api,s),0)   # still waiting
        self.assertEqual(C.score(self.api,s,C.results_for(s,summ,at(48))),1); self.assertTrue(s['polls']['m2']['no_contest'])
        self.assertEqual(C.post_leaderboards(self.api,s),1); board=self.api.posts[-1]['content']
        self.assertIn('Game e2: no contest (the game was postponed or not finished within 2 days of kickoff), no points',board)
        self.assertIn('with **1/1**',board); self.assertEqual(s['players']['a']['seasons']['2026'],{'points':1,'picks':1})   # the void game counts for nobody
    def test_missing_state_does_not_repost(self):
        with contextlib.redirect_stdout(io.StringIO()): self._missing_state()   # keeps its ::warning:: lines out of the real run's annotations
    def _missing_state(self):
        r=C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p)
        self.assertEqual((r['new_week'],self.api.posts),(0,[])); self.assertIn('mode fresh',r['warnings'][0])
        r=C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p)                    # the saved empty state doesn't count as a fresh start
        self.assertEqual((r['new_week'],self.api.posts),(0,[]))
        r=C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p,allow_fresh=True)   # owner ran mode fresh
        self.assertEqual(r['new_week'],1); self.assertIn("Pick'em is live",self.api.posts[0]['content']); self.assertNotIn('no_state',C.load_state(self.p))
        self.p.write_text('{broken'); C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p); self.assertTrue(C.load_state(self.p)['no_state'])   # unreadable = missing
    def test_missing_channel(self):
        self.api.__class__=type('A',(FakeAPI,),{'__call__':lambda s,m,p,b=None: [] if p=='/users/@me/guilds' else FakeAPI.__call__(s,m,p,b)})
        self.assertIn('not found',C.run(self.api,NOW,lambda:BOARD,lambda e:{},self.p)['errors'][0])

if __name__=='__main__': unittest.main()
