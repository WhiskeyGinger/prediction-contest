import copy
import unittest
import premium_layout as p

G = p.GUILD
ROLE = "9"
P = "10"
F = "11"
A = "12"
B = "13"


def ch(cid, name, typ=0, parent=None, ow=None):
    return dict(id=cid, name=name, type=typ, parent_id=parent, permission_overwrites=ow or [])


def ow(rid, allow=0, deny=0, kind=0):
    return dict(id=rid, type=kind, allow=str(allow), deny=str(deny))


def fixture():
    channels = [ch(P, "—PREMIUM INTELLIGENCE—", 4, ow=[ow(B, p.VIEW)]), ch(A, "—ADMIN—", 4, ow=[ow(G, deny=p.VIEW)])]
    channels += [ch(str(20+i), n, parent=P, ow=[ow(G, p.READ, p.SEND), ow(B,p.VIEW | p.HISTORY)]) for i,n in enumerate(p.PREMIUM)]
    channels += [ch(str(40+i), n, ow=[ow(G, p.READ, p.SEND)]) for i,n in enumerate(p.FREE)]
    channels += [ch("60", p.ARCHIVE, parent=P, ow=[ow(G, deny=p.VIEW),ow(B,p.VIEW)]), ch("61","smart-money",parent=A,ow=[ow(G,deny=p.VIEW)])]
    roles = [dict(id=G, name="@everyone", permissions="0", managed=False),dict(id=B,name="Whisk3y Intelligence",permissions="0",managed=True)]
    return channels,roles


class Fake:
    def __init__(self,chans,roles):
        self.chans,self.roles=copy.deepcopy(chans),copy.deepcopy(roles)
        self.writes=[]
    def __call__(self,method,path,body=None):
        if method=="GET":
            if path.endswith("/roles"): return copy.deepcopy(self.roles)
            if path.endswith("/channels"): return copy.deepcopy(self.chans)
            if path.endswith("/onboarding"): return dict(prompts=[],default_channel_ids=[])
            if "/members/" in path: return dict(user=dict(bot=True))
            if path=="/guilds/"+G: return dict(owner_id="owner")
            raise ValueError(path)
        self.writes.append((method,path,copy.deepcopy(body)))
        if method=="POST" and path.endswith("/roles"):
            role=dict(body,id=ROLE,managed=False)
            self.roles.append(role);return copy.deepcopy(role)
        if method=="POST" and path.endswith("/channels"):
            obj=dict(body,id=F,parent_id=None);self.chans.append(obj);return copy.deepcopy(obj)
        if method=="PATCH":
            item=next(c for c in self.chans if c["id"]==path.split("/")[-1]);item.update(body);return copy.deepcopy(item)
        raise ValueError((method,path))

def no_onboarding_changes(board,ids):
    return None,"not in onboarding"


class TestLayout(unittest.TestCase):
    def test_plan_never_writes(self):
        c,r=fixture();a=Fake(c,r)
        self.assertEqual(p.run(a,G,c,"plan",no_onboarding_changes),0)
        self.assertEqual(a.writes,[])
    def test_apply_moves_locks_preserves_private_and_bot(self):
        c,r=fixture();a=Fake(c,r)
        self.assertEqual(p.run(a,G,c,"apply",no_onboarding_changes),0)
        by={x["name"]:x for x in a.chans}
        self.assertEqual(by["smart-money"],next(x for x in c if x["name"]=="smart-money"))
        self.assertEqual(by[p.ARCHIVE]["parent_id"],A)
        for n in p.PREMIUM:
            channel=by[n]; perms={x["id"]:x for x in channel["permission_overwrites"]}
            self.assertTrue(int(perms[G]["deny"]) & p.VIEW)
            self.assertTrue(int(perms[ROLE]["allow"]) & p.VIEW)
            self.assertTrue(int(perms[B]["allow"]) & p.VIEW)
            if n=="premium-chat": self.assertTrue(int(perms[ROLE]["allow"]) & p.SEND)
            else: self.assertTrue(int(perms[ROLE]["deny"]) & p.SEND)
        for n in p.FREE:
            channel=by[n]; self.assertEqual(channel["parent_id"],F)
            self.assertTrue(int(next(x for x in channel["permission_overwrites"] if x["id"]==G)["allow"]) & p.VIEW)
        self.assertFalse(any(w[0]=="DELETE" or "/members/" in w[1] for w in a.writes))
        self.assertEqual(next(x for x in a.roles if x["id"]==ROLE)["permissions"],"0")
        # Rerun must not create duplicates.
        a.writes=[]
        self.assertEqual(p.run(a,G,a.chans,"apply",no_onboarding_changes),0)
        self.assertFalse(any(w[0]=="POST" for w in a.writes))
    def test_fail_closed_if_other_role_can_view(self):
        c,r=fixture();r.append(dict(id="bad",name="Unapproved",managed=False,permissions="0"))
        c[2]["permission_overwrites"].append(ow("bad",p.VIEW))
        a=Fake(c,r)
        with self.assertRaises(ValueError): p.run(a,G,c,"apply",no_onboarding_changes)
        self.assertEqual(a.writes,[])
    def test_wrong_guild_or_duplicate_fails_before_writes(self):
        c,r=fixture();a=Fake(c,r)
        with self.assertRaises(ValueError): p.run(a,"other",c,"apply",no_onboarding_changes)
        c.append(copy.deepcopy(c[2]))
        with self.assertRaises(ValueError): p.run(a,G,c,"apply",no_onboarding_changes)
        self.assertEqual(a.writes,[])

if __name__=="__main__":
    unittest.main()
