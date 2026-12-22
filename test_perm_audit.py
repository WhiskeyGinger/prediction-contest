import datetime as dt
import unittest

import perm_audit as A
import starter

G = 'g'
ROLES = [{'id': G, 'name': '@everyone', 'permissions': str(1 << 10), 'position': 0},
         {'id': 'mod', 'name': 'Mod', 'permissions': str((1 << 2) | (1 << 1)), 'position': 3},
         {'id': 'bot', 'name': 'Odds & Ends', 'permissions': str(1 << 3), 'position': 5, 'tags': {'bot_id': '1'}}]


class Audit(unittest.TestCase):
    def test_clean_server(self):
        red, power = A.audit(ROLES, [], G)
        self.assertEqual(red, [])
        self.assertEqual(len(power), 2); self.assertIn('Odds & Ends (bot): Administrator', power)

    def test_risky_setups_flagged(self):
        roles = ROLES + [{'id': 'h', 'name': 'Helper', 'permissions': str(1 << 3), 'position': 2}]
        roles[0] = dict(roles[0], permissions=str((1 << 10) | (1 << 17)))
        chans = [{'name': 'general', 'permission_overwrites': [{'id': G, 'allow': str(1 << 13), 'deny': '0'}]}]
        red, _ = A.audit(roles, chans, G)
        self.assertEqual(len(red), 3)
        self.assertTrue(any('Helper' in r for r in red))
        self.assertTrue(any('#general' in r and 'Manage Messages' in r for r in red))

    def test_premium_readiness(self):
        self.assertEqual(A.premium(ROLES)[0], 'off')
        whop = {'id': 'w', 'name': 'Whop Bot', 'permissions': '0', 'position': 4, 'tags': {'bot_id': '9'}}
        self.assertEqual(A.premium(ROLES + [whop])[0], 'warn')
        self.assertEqual(A.premium(ROLES + [whop, {'id': 'p', 'name': '💎 Premium', 'permissions': '0', 'position': 2}])[0], 'ok')
        self.assertEqual(A.premium(ROLES + [whop, {'id': 'p', 'name': '💎 Premium', 'permissions': '0', 'position': 6}])[0], 'bad')

    def test_main_posts_and_never_prints_names(self):
        import io, contextlib
        api = lambda m, p, b=None: [{'id': G}] if p == '/users/@me/guilds' else ROLES if p.endswith('/roles') else []
        sent = []
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            A.main({'STATUS_WEBHOOK_URL': 'https://discord.com/api/webhooks/1/x', 'SNAP_DIR': '/nonexistent'}, api,
                   send=lambda u, b: sent.append(b))
        self.assertIn('Weekly permission audit', sent[0]['embeds'][0]['title'])
        self.assertNotIn('Mod', out.getvalue())

    def test_started_monday_morning_only(self):
        mon = dt.datetime(2026, 12, 21, 7, 52, tzinfo=starter.CENTRAL)
        self.assertIn('restore-check.yml', [j[2] for j in starter.due(mon)])
        self.assertNotIn('restore-check.yml', [j[2] for j in starter.due(mon + dt.timedelta(days=1))])
        self.assertNotIn('restore-check.yml', [j[2] for j in starter.due(mon.replace(hour=8))])


if __name__ == '__main__':
    unittest.main()
