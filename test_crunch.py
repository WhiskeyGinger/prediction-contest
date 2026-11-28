import unittest, datetime as dt, tempfile
from pathlib import Path
import crunch as C
C.LEAGUES=['nfl']

NOW=dt.datetime(2026,11,29,21,0,tzinfo=dt.timezone.utc)
def ev(i,state,period,clock,away,ascore,home,hscore,completed=False,odds=None,start='2026-11-29T18:00Z'):
    comp=lambda ab,ha,sc,tid:{'homeAway':ha,'score':str(sc),'team':{'id':tid,'abbreviation':ab,'shortDisplayName':ab.title()}}
    c={'competitors':[comp(away,'away',ascore,'1'),comp(home,'home',hscore,'2')],'status':{'period':period,'displayClock':clock,'type':{'state':state,'completed':completed}},
       'broadcasts':[{'names':['FOX']}],'situation':{'possession':'1','downDistanceText':'3rd & 4 at DET 35'}}
    if odds: c['odds']=[odds]
    return {'id':i,'date':start,'competitions':[c]}

class Crunch(unittest.TestCase):
    def setUp(self): self.d=tempfile.TemporaryDirectory(); self.p=Path(self.d.name,'s.json'); self.sent=[]
    def tearDown(self): self.d.cleanup()
    def send(self,h,p): self.sent.append(p); return True
    def run_board(self, events, s=None, now=NOW):
        s=s or C.load_state(self.p); n,busy=C.tick(s,now,lambda url:{'events':events},self.send,'H'); return s,n,busy

    def test_close_late_game_alerts_once(self):
        g=[ev('1','in',4,'3:12','CHI',20,'DET',23)]
        s,n,busy=self.run_board(g); self.assertEqual((n,busy),(1,True))
        e=self.sent[0]['embeds'][0]; self.assertEqual(e['title'],'🔥 CRUNCH TIME · Chi 20 @ Det 23')
        self.assertEqual(e['description'],'🏈 NFL · 4th quarter · 3:12 left\n🏈 Chi ball · 3rd & 4 at DET 35\n📺 FOX')
        _,n,_=self.run_board([ev('1','in',4,'1:40','CHI',23,'DET',23)],s); self.assertEqual(n,0)
    def test_not_close_or_not_late(self):
        _,n,_=self.run_board([ev('1','in',4,'2:00','CHI',10,'DET',24),ev('2','in',3,'2:00','GB',20,'MIN',21),ev('3','in',4,'6:30','NE',20,'NYJ',21)])
        self.assertEqual(n,0)
    def test_overtime_then_final(self):
        s,n,_=self.run_board([ev('1','in',5,'10:00','CHI',23,'DET',23)]); self.assertEqual(n,1); self.assertIn('⏱️ OVERTIME',self.sent[0]['embeds'][0]['title'])
        s,n,_=self.run_board([ev('1','post',5,'0:00','CHI',26,'DET',23,completed=True)],s); self.assertEqual(n,1)
        last=self.sent[-1]; self.assertEqual(last['embeds'][0]['title'],'🏁 FINAL · Chi 26 @ Det 23'); self.assertEqual(last['embeds'][0]['description'],'🏈 NFL · **Chi** win')
        self.assertNotIn('content',last) if not C.PING_ROLE_ID else None
        _,n,busy=self.run_board([ev('1','post',5,'0:00','CHI',26,'DET',23,completed=True)],s); self.assertEqual((n,busy),(0,False))
    def test_upset_watch(self):
        s,n,_=self.run_board([ev('1','pre',0,'0:00','CHI',0,'DET',0,odds={'details':'DET -9.5','spread':-9.5},start='2026-11-29T22:00Z')])
        self.assertEqual(n,0)
        _,n,_=self.run_board([ev('1','in',4,'12:00','CHI',17,'DET',10)],s); self.assertEqual(n,1)
        e=self.sent[0]['embeds'][0]; self.assertIn('😱 UPSET WATCH',e['title']); self.assertTrue(e['description'].startswith('DET were 9.5-point favorites'))
    def test_quiet_day_exits(self):
        _,n,busy=self.run_board([ev('1','pre',0,'0:00','CHI',0,'DET',0,start='2026-11-30T03:00Z')]); self.assertEqual((n,busy),(0,False))
        _,_,busy=self.run_board([ev('1','pre',0,'0:00','CHI',0,'DET',0,start='2026-11-29T22:00Z')]); self.assertTrue(busy)   # starts within 75 min
    def test_failed_send_retries(self):
        self.send=lambda h,p: False
        s,n,_=self.run_board([ev('1','in',4,'3:12','CHI',20,'DET',23)]); self.assertEqual(n,0)
        self.send=lambda h,p: self.sent.append(p) or True
        _,n,_=self.run_board([ev('1','in',4,'3:00','CHI',20,'DET',23)],s); self.assertEqual(n,1)
    def test_college_top25_only_and_nba(self):
        def rk(e,a,h):
            for c,r in zip(e['competitions'][0]['competitors'],(a,h)): c['curatedRank']={'current':r}
            return e
        gs=C.parse({'events':[rk(ev('1','in',4,'2:00','OSU',20,'MICH',21),3,99),rk(ev('2','in',4,'2:00','KU',20,'KSU',21),99,99)]},'ncaaf')
        self.assertEqual([g['away']['name'] for g in gs],['#3 Osu'])
        g=C.parse({'events':[ev('9','in',4,'2:30','LAL',101,'BOS',104)]},'nba')[0]
        self.assertEqual(C.checks(g,C.RULES['nba'],{}),['crunch'])
        self.assertEqual(C.message(g,'crunch',{})['description'],'🏀 NBA · 4th quarter · 2:30 left\n📺 FOX')
        g2=C.parse({'events':[ev('9','in',4,'2:30','LAL',96,'BOS',104)]},'nba')[0]; self.assertEqual(C.checks(g2,C.RULES['nba'],{}),[])
    def test_thread_opened_once_and_final_posted_inside(self):
        calls=[]
        def bot(m,path,body=None):
            calls.append((m,path,body)); return {'id':'T1'} if path.endswith('/threads') else {}
        self.send=lambda h,p: self.sent.append(p) or {'id':'M1','channel_id':'C1'}
        s=C.load_state(self.p); C.tick(s,NOW,lambda u:{'events':[ev('1','in',4,'3:12','CHI',20,'DET',23)]},self.send,'H',bot)
        self.assertEqual(calls,[('POST','/channels/C1/messages/M1/threads',{'name':'Chi @ Det: live chat','auto_archive_duration':60})])
        C.tick(s,NOW,lambda u:{'events':[ev('1','in',5,'9:00','CHI',23,'DET',23)]},self.send,'H',bot)   # overtime: no second thread
        self.assertEqual(len([c for c in calls if c[1].endswith('/threads')]),1)
        C.tick(s,NOW,lambda u:{'events':[ev('1','post',5,'0:00','CHI',26,'DET',23,completed=True)]},self.send,'H',bot)
        self.assertEqual(calls[-1][1],'/channels/T1/messages'); self.assertIn('FINAL',calls[-1][2]['embeds'][0]['title'])
    def test_clock(self): self.assertEqual((C.seconds('3:12'),C.seconds('0.4'),C.seconds(None)),(192,0,None))

if __name__=='__main__': unittest.main()
