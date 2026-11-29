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
    def http(self, method, url, payload, files=None):
        self.calls.append((method,url.replace('?with_components=true','').replace('&with_components=true',''))); return (True,{'id':'m1'}) if method=='POST' else (self.patch_ok,{})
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

class Picture(unittest.TestCase):
    def setUp(self): self.calls=[]; self.s={'board':{}}
    def http(self, method, url, payload, files=None):
        self.calls.append((method,bool(files),payload)); return (True,{'id':'m1'})
    def pic(self, games, now):
        p=Path(tempfile.mkdtemp(),'b.png'); p.write_bytes(b'\x89PNG'+b'0'*2000); return ('scoreboard-x.png',str(p))

    def test_picture_replaces_lists_and_text_is_fallback(self):
        g=games([ev('1','in',4,'2:00','GB',20,'MIN',21)])
        C.update_board(self.s,NOW,g,'https://h',self.http,picture=self.pic)
        m,f,p=self.calls[0]; self.assertEqual((m,f),('POST',True))
        e=p['embeds'][0]; self.assertEqual(e['image'],{'url':'attachment://scoreboard-x.png'}); self.assertEqual(e['fields'],[])
        C.update_board(self.s,NOW+dt.timedelta(minutes=2),games([ev('1','in',4,'1:00','GB',27,'MIN',21)]),'https://h',self.http,picture=lambda g,n:None)
        m,f,p=self.calls[-1]; self.assertEqual((m,f),('PATCH',False)); self.assertTrue(p['embeds'][0]['fields']); self.assertEqual(p['attachments'],[])

    def test_rejected_picture_edit_falls_back_to_text(self):
        g=games([ev('1','in',4,'2:00','GB',20,'MIN',21)]); C.update_board(self.s,NOW,g,'https://h',self.http,picture=self.pic)
        def http2(method,url,payload,files=None):
            self.calls.append((method,bool(files),payload)); return (not files,{})
        r=C.update_board(self.s,NOW+dt.timedelta(minutes=2),games([ev('1','in',4,'1:00','GB',27,'MIN',21)]),'https://h',http2,picture=self.pic)
        self.assertEqual(r,'edited'); self.assertEqual([(m,f) for m,f,_ in self.calls[-2:]],[('PATCH',True),('PATCH',False)])

    @unittest.skipUnless(__import__('cardkit').chrome(),'needs Chrome (present on GitHub runners)')
    def test_real_render(self):
        import os; os.environ['DISCORD_PICK_IMAGES']='on'
        try: r=C.board_picture(games([ev('1','in',4,'2:00','GB',20,'MIN',21),ev('2','pre',0,'0:00','KC',0,'BUF',0,start='2026-11-30T01:20Z')]),NOW)
        finally: os.environ.pop('DISCORD_PICK_IMAGES')
        self.assertTrue(r and Path(r[1]).read_bytes()[:4]==b'\x89PNG')

    def test_board_card_escapes_and_handles_empty(self):
        import cards
        g=games([ev('1','in',4,'2:00','GB',20,'MIN',21)])[0]; g['away']['abbr']='<b>'
        page,h=cards.live_board_html([('LIVE NOW',[(g,'Q4 2:00',True)])],'3:00 PM CT','NFL')
        self.assertIn('&lt;b&gt;',page); self.assertIn('CLOSE',page); self.assertNotIn('<b>',page.split('<body>')[1])
        page,h=cards.live_board_html([('LIVE NOW',[])],'3:00 PM CT'); self.assertIn('No games right now',page)


class Buttons(unittest.TestCase):
    def test_espn_link_buttons_with_fallback(self):
        C.LEAGUES=['nfl','nba']; calls=[]
        try:
            def http(method,url,payload,files=None):
                calls.append((url,payload.get('components'))); return ('with_components' not in url,{'id':'m1'})   # this webhook refuses buttons
            s={'board':{}}; self.assertEqual(C.update_board(s,NOW,games([ev('1','in',4,'2:00','GB',20,'MIN',21)]),'https://h',http),'posted')
            self.assertEqual([b['label'] for b in calls[0][1][0]['components']],['NFL live','NBA live'])
            self.assertTrue(calls[0][1][0]['components'][0]['url'].startswith('https://www.espn.com/'))
            self.assertIsNone(calls[1][1])                                     # sent again without buttons
        finally: C.LEAGUES=['nfl']


class Refresh(unittest.TestCase):
    def test_board_mode_always_redraws_and_text_to_picture_counts(self):
        calls=[]; s={'board':{}}
        def http(method,url,payload,files=None): calls.append((method,bool(files))); return (True,{'id':'m1'})
        g=games([ev('1','pre',0,'0:00','KC',0,'BUF',0,start='2026-11-30T01:20Z')])
        C.update_board(s,NOW,g,'https://h',http,picture=lambda g,n:None)                       # text board posted
        pic=lambda g,n:('b.png',__import__('tempfile').mkstemp()[1])
        Path(pic(None,None)[1])
        def realpic(g,n):
            p=Path(tempfile.mkdtemp(),'b.png'); p.write_bytes(b'\x89PNG'+b'0'*2000); return ('b.png',str(p))
        self.assertEqual(C.update_board(s,NOW+dt.timedelta(minutes=2),g,'https://h',http,picture=realpic),'edited')   # same scores, now a picture
        self.assertEqual(C.update_board(s,NOW+dt.timedelta(minutes=4),g,'https://h',http,picture=realpic),'unchanged')
        self.assertEqual(C.update_board(s,NOW+dt.timedelta(minutes=4,seconds=5),g,'https://h',http,force=True,picture=realpic),'edited')


class TwelveLive(unittest.TestCase):
    def test_up_to_twelve_live_games(self):
        evs=[ev(str(i),'in',2,'5:00','T%dA'%i,i,'T%dB'%i,0) for i in range(15)]
        live,_,_=C.board_sections(games(evs),NOW,C.MAX_LIVE); self.assertEqual(len(live),12)
        L,_,_=C.board_lines(games(evs),NOW); self.assertEqual(len(L),12)
