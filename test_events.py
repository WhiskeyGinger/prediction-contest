import unittest, datetime as dt, tempfile
from pathlib import Path
import events as E

NOW=dt.datetime(2026,11,28,7,0,tzinfo=dt.timezone.utc)
def ev(i,away,home,when,ar=99,hr=99,state='pre',tv='NBC'):
    c=lambda n,ha,r:{'homeAway':ha,'curatedRank':{'current':r},'team':{'shortDisplayName':n}}
    return {'id':i,'date':when,'competitions':[{'competitors':[c(away,'away',ar),c(home,'home',hr)],'broadcasts':[{'names':[tv]}],'status':{'type':{'state':state}}}]}
NFL={'season':{'type':2},'events':[ev('1','Seahawks','49ers','2026-11-30T01:20Z'),   # Sun 7:20 PM CT -> SNF
                                   ev('2','Jets','Dolphins','2026-11-29T18:00Z'),    # Sun noon -> skip
                                   ev('3','Panthers','Buccaneers','2026-12-01T01:15Z',tv='ESPN'),  # Mon night
                                   ev('4','Bears','Lions','2026-11-27T21:30Z',state='post')]}      # already played
CFB={'season':{'type':2},'events':[ev('5','Michigan','Ohio State','2026-11-28T17:00Z',ar=12,hr=21,tv='FOX'),ev('6','Duke','Wake Forest','2026-11-28T20:00Z',hr=8)]}

class Api:
    def __init__(self): self.calls=[]
    def __call__(self,m,path,body=None):
        self.calls.append((m,path,body))
        if path=='/users/@me/guilds': return [{'id':'G'}]
        return {'id':'E%d'%len(self.calls)}

class Events(unittest.TestCase):
    def test_picks_and_creates_once(self):
        d=tempfile.mkdtemp(); p=Path(d,'s.json'); api=Api()
        r=E.run(api,NOW,[('nfl',NFL),('ncaaf',CFB)],p)
        self.assertEqual(sorted(r['created']),sorted(['🏈 Sunday Night Football: Seahawks @ 49ers','🏈 Monday Night Football: Panthers @ Buccaneers','🎓 #12 Michigan @ #21 Ohio State']))
        body=next(b for m,pth,b in api.calls if b and 'Sunday Night' in b['name'])
        self.assertEqual((body['entity_type'],body['privacy_level'],body['entity_metadata']),(3,2,{'location':'#pick-talk'}))
        self.assertEqual(body['scheduled_start_time'],'2026-11-30T01:20:00+00:00'); self.assertEqual(body['scheduled_end_time'],'2026-11-30T04:50:00+00:00')
        self.assertIn('📺 NBC',body['description']); self.assertIn("Pick'em",body['description'])
        self.assertEqual(E.run(api,NOW,[('nfl',NFL),('ncaaf',CFB)],p)['created'],[])
    def test_no_copy_when_discord_already_has_it(self):
        d=tempfile.mkdtemp(); p=Path(d,'s.json')
        have=[{'id':'1','name':'🏈 Sunday Night Football: Seahawks @ 49ers','scheduled_start_time':'2026-11-30T01:20:00+00:00','entity_type':3},
              {'id':'2','name':'🏈 Sunday Night Football: Seahawks @ 49ers','scheduled_start_time':'2026-11-30T01:20:00+00:00','entity_type':3}]
        class A(Api):
            def __call__(self,m,path,body=None):
                if m=='GET' and path.endswith('/scheduled-events'): self.calls.append((m,path,body)); return have
                return Api.__call__(self,m,path,body)
        api=A(); r=E.run(api,NOW,[('nfl',NFL),('ncaaf',CFB)],p)   # state file is empty, like a lost cache
        self.assertNotIn('🏈 Sunday Night Football: Seahawks @ 49ers',r['created'])
        self.assertEqual(r['removed'],['🏈 Sunday Night Football: Seahawks @ 49ers'])
        self.assertIn(('DELETE','/guilds/G/scheduled-events/2',None),api.calls)
        self.assertNotIn(('DELETE','/guilds/G/scheduled-events/1',None),api.calls)
    def test_thanksgiving_and_thursday(self):
        g=lambda when:E.games({'events':[ev('9','A','B',when)]},'nfl')[0]
        self.assertEqual(E.pick(g('2026-11-26T17:30Z')),'🏈 Thursday: A @ B')            # Thanksgiving afternoon
        self.assertEqual(E.pick(g('2026-12-04T01:15Z')),'🏈 Thursday Night Football: A @ B')
    def test_daylight_saving_prime_time(self):
        g=lambda when:E.games({'events':[ev('9','A','B',when)]},'nfl')[0]
        self.assertEqual(E.pick(g('2026-09-14T00:20Z')),'🏈 Sunday Night Football: A @ B')      # Sep 13, 7:20 PM CDT
        self.assertEqual(E.pick(g('2026-09-18T00:15Z')),'🏈 Thursday Night Football: A @ B')    # Sep 17, 7:15 PM CDT
        self.assertIsNone(E.pick(g('2026-09-13T17:00Z')))                                        # Sunday noon CDT: no event
        self.assertEqual(E.pick(g('2026-12-07T01:20Z')),'🏈 Sunday Night Football: A @ B')      # Dec 6, 7:20 PM CST
        self.assertEqual(E.pick(g('2026-12-11T01:15Z')),'🏈 Thursday Night Football: A @ B')    # Dec 10, 7:15 PM CST

if __name__=='__main__': unittest.main()
