import unittest
import lab_pins as L
from layout import LAB

class Api:
    def __init__(self, pins=()):
        self.calls=[]; self.pins=list(pins)
    def __call__(self, method, path, body=None):
        self.calls.append((method,path))
        if path.endswith('/pins'): return self.pins
        if method=='POST' and path.endswith('/messages'): return {'id':'new'}
        return []

CHANS=[{'id':'cat','type':4,'name':LAB},{'id':'a','type':0,'parent_id':'cat','name':'🥃┃grads-plus-shoen','position':2},
       {'id':'b','type':0,'parent_id':'cat','name':'🤖┃my-assistant','position':1},{'id':'c','type':0,'parent_id':'x','name':'🪤┃resting-orders'}]

class Pins(unittest.TestCase):
    def test_cards_fit_discord_limits(self):
        for k,c in L.CARDS.items():
            e=L.embed(k,c); self.assertIn(L.MARK,e['footer']['text'])
            self.assertTrue(all(len(f['value'])<=1024 for f in e['fields']))
    def test_plan_changes_nothing(self):
        api=Api(); out=[]
        self.assertEqual(L.run(api,'g',CHANS,'plan',out.append),0)
        self.assertFalse(any(m in ('POST','PUT','PATCH') for m,_ in api.calls)); self.assertIn('NO CARD',' '.join(out))
    def test_apply_posts_and_pins_only_lab_channels_with_cards(self):
        api=Api(); L.run(api,'g',CHANS,'apply',lambda *a: None)
        self.assertIn(('POST','/channels/a/messages'),api.calls); self.assertIn(('PUT','/channels/a/pins/new'),api.calls)
        self.assertFalse(any('/channels/b/' in p and m!='GET' for m,p in api.calls))      # no card: untouched
        self.assertFalse(any('/channels/c/' in p for m,p in api.calls))                   # not in the test lab
    def test_rerun_edits_the_pinned_card(self):
        api=Api(pins=[{'id':'old','embeds':[{'footer':{'text':L.MARK+' · x'}}]}]); L.run(api,'g',CHANS,'apply',lambda *a: None)
        self.assertIn(('PATCH','/channels/a/messages/old'),api.calls); self.assertNotIn(('POST','/channels/a/messages'),api.calls)

class TidyDec13(unittest.TestCase):
    def test_no_cards_for_deleted_channels(self):
        for gone in ('favorite-orders','smart-bar','line-move-watcher','the--leaderboard','weekly-pick-ems'):
            self.assertNotIn(gone,L.CARDS)
    def test_kalshi_practice_channels_still_get_their_card(self):
        chans=CHANS+[{'id':'k','type':0,'parent_id':L.KALSHI_ID,'name':'🪤┃resting-orders'},
                     {'id':'p','type':0,'parent_id':L.KALSHI_ID,'name':'📈┃kalshi-picks'}]
        api=Api(); L.run(api,'g',chans,'apply',lambda *a: None)
        self.assertIn(('POST','/channels/k/messages'),api.calls)
        self.assertFalse(any('/channels/p/' in p for m,p in api.calls))                  # members' channel, no card: untouched

if __name__=='__main__': unittest.main()
