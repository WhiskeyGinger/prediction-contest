import unittest

import barkeep as K
import whisk3y as W


class Fake:
    def __init__(self):
        self.calls, self.nick, self.refuse = [], None, False
        self.roles = [{'id': 'prem', 'name': 'Premium Member', 'position': 5, 'permissions': '0'},
                      {'id': 'admin', 'name': 'Admin', 'position': 7, 'permissions': '8'},
                      {'id': 'mainrole', 'name': 'Odds & Ends', 'position': 9, 'permissions': '8', 'managed': True}]
        self.members = {'me': [], K.SCANNER_BOT: [], 'main': ['mainrole']}
        self.chans = [{'id': 'w', 'type': 0, 'name': 'whisk3y'}, {'id': 'm', 'type': 0, 'name': 'mod-log'}]

    def __call__(self, method, path, body=None):
        if method != 'GET':
            self.calls.append((method, path, body))
        p = path.split('/')
        if path == '/users/@me': return {'id': 'main'}
        if path.endswith('/members/@me'): raise RuntimeError('Discord 403: Missing Permissions')
        if path.endswith('/members/me') and method == 'PATCH':
            if self.refuse: raise RuntimeError('Discord 403')
            self.nick = body['nick']; return {}
        if '/roles/' in path and method == 'PUT': self.members[p[4]].append(p[6]); return {}
        if path.endswith('/roles'):
            if method == 'POST': r = dict(body, id='r%d' % len(self.roles), position=1); self.roles.append(r); return r
            if method == 'PATCH':
                for b in body: next(r for r in self.roles if r['id'] == b['id'])['position'] = b['position']
            return self.roles
        if '/members/' in path: return {'roles': self.members[p[4]], 'nick': self.nick if p[4] == 'me' else None}
        if '/permissions/' in path:
            next(c for c in self.chans if c['id'] == p[2]).setdefault('permission_overwrites', []).append(dict(body, id=p[4]))
        return {}


class Barkeep(unittest.TestCase):
    def test_sets_up_once_then_changes_nothing(self):
        f, lines = Fake(), []
        K.setup(f, f, 'g', 'me', f.chans, {}, lines.append)
        self.assertEqual(f.nick, 'Barkeep')
        self.assertTrue(f.calls[1][2]['avatar'].startswith('data:image/png;base64,iVBOR'))
        by = {r['name']: r for r in f.roles}
        self.assertEqual((by['Moderator']['permissions'], by['Moderator']['hoist']), ('0', True))
        self.assertEqual(int(by['Barkeep tools']['permissions']), (1 << 13) | (1 << 40))      # no ban, no kick, no manage roles
        self.assertEqual(by['Barkeep tools']['position'], 5)                                   # above members, never above staff
        self.assertEqual(f.members[K.SCANNER_BOT], [by['Barkeep tools']['id']])
        self.assertEqual(len(lines), 5)
        f.calls.clear()
        K.setup(f, f, 'g', 'me', f.chans, {}, lines.append)
        self.assertEqual(f.calls, [])

    def test_a_refused_name_never_repeats_the_picture(self):
        f = Fake()
        f.refuse = True
        K.setup(f, f, 'g', 'me', f.chans, {}, lambda *a: None)
        self.assertFalse(any(c[1] == '/users/@me' for c in f.calls))

    def test_never_takes_over_a_role_with_other_powers(self):
        f, lines = Fake(), []
        f.roles.append({'id': 'x', 'name': 'Moderator', 'position': 3, 'permissions': '8192'})
        K.setup(f, f, 'g', 'me', f.chans, {}, lines.append)
        self.assertNotIn('x', f.members['me'])
        self.assertTrue(any('left alone' in l for l in lines))

    def test_other_name_and_dashboard_bot(self):
        self.assertEqual(K.name({'AGENT_NAME': '  Foreman '}), 'Foreman')
        self.assertIn(K.SCANNER_BOT, W.relay_ids({}))
