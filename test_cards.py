import json, os, unittest, urllib.error
import contest as _c; _c.REWARDS=False   # rewards roles are tested in test_rewards.py
from pathlib import Path
import cardkit, cards, crunch as C, contest

G={'id':'9','league':'nfl','state':'in','period':4,'clock':'3:12','secs':192,'tv':'FOX','poss':'','down':'',
   'away':{'id':'1','abbr':'CHI','name':'Bears','score':20,'color':'0B162A'},'home':{'id':'2','abbr':'DET','name':'Lions <b>','score':23,'color':'zzz'}}

def fake_render(html, name, height=560):
    p=Path('/tmp',name); p.write_bytes(b'\x89PNG'+b'0'*2000); return str(p)

class Cards(unittest.TestCase):
    def test_scoreboard_content_and_escaping(self):
        h=cards.scoreboard_html(G,'crunch','4th quarter · 3:12 left')
        for s in ('CRUNCH TIME','>CHI<','>DET<','>20<','>23<','4th quarter · 3:12 left','ON FOX','LIONS &lt;B&gt;','>NFL<'): self.assertIn(s,h)
        self.assertNotIn('Lions <b>',h); self.assertNotIn('LIONS <B>',h)
        self.assertEqual(cards._color(G['home'],1),cards.FALLBACK[1]); self.assertEqual(cards._color(G['away'],0),'#0B162A')
        self.assertIn('FINAL',cards.scoreboard_html(G,'final','Final'))
    def test_leaderboard_escapes_names(self):
        h=cards.leaderboard_html('Week 13',[('<script>x</script>',3,50)],'Best this week: 3/4')
        self.assertIn('&lt;script&gt;',h); self.assertNotIn('<script>',h); self.assertIn('3 pts',h)
    def test_off_by_default(self):
        os.environ.pop('DISCORD_PICK_IMAGES',None); p=C.with_card(C.payload([C.message(G,'crunch',{})]),G,'crunch')
        self.assertNotIn('_card',p)
    @unittest.skipUnless(cardkit.chrome(),'needs Chrome (present on GitHub runners)')
    def test_real_render(self):
        # A cold Chrome start on a busy runner sometimes takes longer than 40 s (Dec 9 failure); the real run
        # falls back to a text post then, so retry here instead of failing the whole Pick'em run.
        p=None
        for _ in range(3):
            p=cardkit.render(cards.scoreboard_html(G,'final','Final'),'t.png',timeout=90)
            if p: break
        self.assertTrue(p and Path(p).read_bytes()[:4]==b'\x89PNG')

class Deliver(unittest.TestCase):
    def setUp(self): self.reqs=[]
    def opener(self, fail_multipart=False):
        test=self
        class R:
            status=200
            def __enter__(s): return s
            def __exit__(s,*a): return False
            def read(s): return b'{"id":"m1","channel_id":"c1"}'
        def op(req,timeout):
            test.reqs.append(req)
            if fail_multipart and req.headers['Content-type'].startswith('multipart'): raise urllib.error.HTTPError(req.full_url,413,'big',{},None)
            return R()
        return op
    def card_payload(self):
        os.environ['DISCORD_PICK_IMAGES']='on'
        try: return C.with_card(C.payload([C.message(G,'crunch',{})]),G,'crunch')
        finally: os.environ.pop('DISCORD_PICK_IMAGES',None)
    def test_multipart_when_on(self):
        p=self.card_payload(); self.assertIn('_card',p)
        r=C.deliver('https://d/api/webhooks/1/t',p,self.opener(),lambda s:None,render=fake_render)
        self.assertEqual(r['id'],'m1'); q=self.reqs[0]; self.assertTrue(q.headers['Content-type'].startswith('multipart/form-data'))
        self.assertIn(b'attachment://crunch-9-crunch.png',q.data); self.assertNotIn(b'_card',q.data)
    def test_render_failure_sends_plain(self):
        r=C.deliver('https://d/api/webhooks/1/t',self.card_payload(),self.opener(),lambda s:None,render=lambda h,n:None)
        self.assertTrue(r); self.assertEqual(self.reqs[0].headers['Content-type'],'application/json'); self.assertNotIn('image',json.loads(self.reqs[0].data)['embeds'][0])
    def test_upload_refused_sends_plain(self):
        r=C.deliver('https://d/api/webhooks/1/t',self.card_payload(),self.opener(True),lambda s:None,render=fake_render)
        self.assertTrue(r); self.assertEqual(self.reqs[-1].headers['Content-type'],'application/json')

class Leaderboard(unittest.TestCase):
    def state(self):
        return {'polls':{'m':{'week':'k','scored':True,'title':'A @ B','winner':'A'}},'weeks':{'k':{'label':'Week 13','leaderboard':False}},
                'players':{'u1':{'name':'Ann','points':3,'picks':4,'weeks':{'k':1}}},'channel':'c'}
    def test_picture_posted_when_on(self):
        os.environ['DISCORD_PICK_IMAGES']='on'; calls=[]
        class Api:
            def __call__(s,*a): calls.append(('json',)+a); return {}
            def upload(s,path,body,files): calls.append(('upload',path,body['content'][:20],[f[0] for f in files])); return {}
        orig=cardkit.render; cardkit.render=fake_render
        try: self.assertEqual(contest.post_leaderboards(Api(),self.state()),1)
        finally: cardkit.render=orig; os.environ.pop('DISCORD_PICK_IMAGES',None)
        self.assertEqual(calls[0][0],'upload'); self.assertEqual(calls[0][3],['pickem-k.png']); self.assertEqual(len(calls),1)
    def test_upload_failure_falls_back_to_text(self):
        os.environ['DISCORD_PICK_IMAGES']='on'; calls=[]
        class Api:
            def __call__(s,*a): calls.append('json'); return {}
            def upload(s,*a): raise RuntimeError('Discord 413 on upload')
        orig=cardkit.render; cardkit.render=fake_render
        try: contest.post_leaderboards(Api(),self.state())
        finally: cardkit.render=orig; os.environ.pop('DISCORD_PICK_IMAGES',None)
        self.assertEqual(calls,['json'])

if __name__=='__main__': unittest.main()
