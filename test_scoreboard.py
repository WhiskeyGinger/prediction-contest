import unittest, datetime as dt, json, tempfile
from pathlib import Path
import crunch as C
from test_crunch import ev, NOW
C.LEAGUES=['nfl']

def games(events): return C.parse({'events':events},'nfl')

class Board(unittest.TestCase):
    def test_sections_and_order(self):
        g=games([ev('1','in',2,'5:00','CHI',7,'DET',3),ev('2','in',4,'2:00','GB',20,'MIN',21),
                 ev('3','pre',0,'0:00','KC',0,'BUF',0,start='2026-11-30T01:20Z'),ev('4','post',4,'0:00','NYJ',10,'MIA',24,completed=True,start='2026-11-29T18:00Z'),
                 ev('5','pre',0,'0:00','SF',0,'SEA',0,start='2026-12-03T01:20Z')])
        L,U,F=C.board_lines(g,NOW)
        self.assertTrue(L[0].startswith('🏈 **Gb 20 @ Min 21** · Q4 2:00 · FOX 🔥'))          # late and close first, flagged
        self.assertIn('Chi 7 @ Det 3',L[1])
        self.assertEqual(len(U),1); self.assertIn('Kc @ Buf · 7:20 PM CT',U[0])               # games days away are left out
        self.assertEqual(F,['🏈 Nyj 10 @ **Mia 24**'])
        m=C.board_message(g,NOW); self.assertEqual(m['allowed_mentions'],{'parse':[]}); self.assertNotIn('content',m)
        for f in m['embeds'][0]['fields']: self.assertLessEqual(len(f['value']),1024)

    def test_empty_board(self):
        e=C.board_message([],NOW)['embeds'][0]; self.assertIn('No games live right now.',json.dumps(e))

class Update(unittest.TestCase):
    def setUp(self): self.calls=[]; self.s={'board':{}}
    def http(self, method, url, payload):
        self.calls.append((method,url)); return (True,{'id':'m1'}) if method=='POST' else (self.patch_ok,{})
    patch_ok=True

    def test_post_edit_throttle_and_unchanged(self):
        g1=games([ev('1','in',4,'2:00','GB',20,'MIN',21)]); g2=games([ev('1','in',4,'1:30','GB',23,'MIN',21)])
        self.assertEqual(C.update_board(self.s,NOW,g1,'https://h',self.http),'posted')
        self.assertEqual(C.update_board(self.s,NOW+dt.timedelta(seconds=20),g2,'https://h',self.http),'too_soon')
        self.assertEqual(C.update_board(self.s,NOW+dt.timedelta(seconds=70),g1,'https://h',self.http),'unchanged')
        self.assertEqual(C.update_board(self.s,NOW+dt.timedelta(seconds=70),g2,'https://h',self.http),'edited')
        self.assertEqual(self.calls[-1],('PATCH','https://h/messages/m1'))

    def test_deleted_message_is_reposted(self):
        g=games([ev('1','in',4,'2:00','GB',20,'MIN',21)])
        C.update_board(self.s,NOW,g,'https://h',self.http); self.patch_ok=False
        g2=games([ev('1','in',4,'1:00','GB',27,'MIN',21)])
        self.assertEqual(C.update_board(self.s,NOW+dt.timedelta(minutes=2),g2,'https://h',self.http),'posted')

    def test_tick_keeps_board_without_touching_alerts(self):
        d=tempfile.mkdtemp(); s=C.load_state(Path(d,'s.json')); sent=[]
        C.tick(s,NOW,lambda u:{'events':[ev('1','in',2,'5:00','CHI',7,'DET',3)]},lambda h,p:sent.append(p) or True,'H',None,'https://board',self.http)
        self.assertEqual(sent,[]); self.assertEqual(self.calls[0][0],'POST'); self.assertEqual(s['board']['id'],'m1')
        C.tick(s,NOW,lambda u:{'events':[ev('1','in',2,'5:00','CHI',7,'DET',3)]},lambda h,p:True,'H')   # no board hook: board untouched
        self.assertEqual(len(self.calls),1)

if __name__=='__main__': unittest.main()
