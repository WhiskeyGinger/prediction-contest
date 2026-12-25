import unittest

import testsboard as TB


class Board(unittest.TestCase):
    def test_line(self):
        self.assertEqual(TB.line('X', 3, 1, 5.0, 0.12), '🟢 **X** · 3–1 · **75% won** · +$5.00 · avg +12.0%/trade')
        self.assertIn('no finished trades yet', TB.line('Y', 0, 0))

    def test_sections_and_win_rates(self):
        paper = {'by_kind': {'lines': {'by_formula': {'v2': {'won': 7, 'lost': 3, 'pnl': 4.0, 'roi': 0.04, 'open': 2}}},
                             'weather': {'by_formula': {'v1': {'won': 0, 'lost': 5, 'pnl': -50, 'roi': -1}}}}}
        shadow = {'tests': {'whale-test': {'record': {'won': 6, 'lost': 4, 'pnl': 1, 'roi': 0.01}, 'closing_price': {'avg': 0.004}},
                            'steam-test': {'retired': '2026-12-02', 'record': {}}}}
        live, tests, retired = TB.kalshi_lines(paper, shadow)
        self.assertIn('**70% won**', live[0])
        self.assertIn('🐋 Whale follow** · 6–4 · **60% won**', tests[0])
        self.assertEqual(len(retired), 2)
        s = {'graduate_scoreboard': {'wins': 5, 'losses': 5, 'pnl': -1, 'avg_return': -0.01},
             'graduate_filters': {'filters': {'x': {'text': 'Heavy selling', 'blocked': 4, 'rugs_blocked': 1, 'winners_blocked': 2}}},
             'strategy_lab': {'strategies': {'now': {'name': 'Current', 'all': {'finished': 10, 'win_rate': 0.4, 'pnl': -3, 'avg_return': -0.03}}}}}
        posted, practice, signals = TB.meme_lines(s, {'scoreboard': {'closed': 10, 'wins': 0, 'pnl': -67}}, {})
        self.assertIn('**50% won**', posted[0])
        self.assertIn("🔭 Mitch's** · 0–10 · **0% won**", ' '.join(practice))
        self.assertIn('Heavy selling', ' '.join(signals))
        self.assertIn('4–6 · **40% won**', TB.lab_lines(s['strategy_lab'], 'live')[0])
        e = TB.embeds((live, tests, retired), (posted, practice, signals), [], [], 'now')
        self.assertTrue(all(len(f['value']) <= 1024 for x in e for f in x['fields']))
        self.assertIn(TB.MARK, e[-1]['footer']['text'])

    def test_post_edits_the_pinned_board(self):
        calls = []
        def api(m, p, b=None):
            calls.append((m, p))
            if p == '/users/@me/guilds': return [{'id': 'g'}]
            if p == '/guilds/g/channels': return [{'id': 'c', 'type': 0, 'name': '🧪┃strategy-testing-lab'}]
            if p == '/channels/c/pins': return [{'id': 'm', 'embeds': [{'footer': {'text': TB.MARK + ' · x'}}]}]
            return {'id': 'n'}
        self.assertEqual(TB.post(api, []), 'edited')
        self.assertIn(('PATCH', '/channels/c/messages/m'), calls)


if __name__ == '__main__':
    unittest.main()


class MitchRetired(unittest.TestCase):
    def test_retired_mitch_shows_white(self):          # retired 2026-12-13 (owner approved)
        _, practice, _ = TB.meme_lines({}, {'scoreboard': {'wins': 0, 'closed': 21, 'pnl': -147.04, 'avg_return': -0.70}, 'retired': '2026-12-13'}, {})
        row = next(l for l in practice if 'Mitch' in l)
        self.assertTrue(row.startswith('⚪')); self.assertIn('retired 2026-12-13', row)


class OwnWorkflowTests(unittest.TestCase):
    def test_breakout_chartfilter_bonddip_and_copy_bot_are_listed(self):   # tests added Dec 8-23 with their own data branches
        others = {'breakout': {'scoreboard': {'closed': 213, 'wins': 89, 'pnl': -194.37, 'avg_return': -0.0913, 'open': 1,
                                              'bad_prices': 40}},
                  'chartfilter': {'scoreboard': {'closed': 0, 'wins': 0}},
                  'bonddip': {'results': {'golden_zone': {'finished': 1, 'wins': 1, 'pnl': 3.01, 'avg_return': 0.30},
                                          'fixed_rules': {'finished': 1, 'wins': 1, 'pnl': 1.7, 'avg_return': 0.17}}}}
        s = {'copy_bot': {'finished': 111, 'wins': 36, 'pnl': -49.59, 'avg_return': -0.0447, 'open': 0}}
        _, practice, _ = TB.meme_lines(s, {}, {}, others)
        text = '\n'.join(practice)
        self.assertIn('**📈 Volume Breakout** · 89–124 · **42% won**', text)
        self.assertIn('40 left out (bad price)', text)
        self.assertIn('📊 Chart Filter · no finished trades yet', text)
        self.assertIn('**🪙 Bonded Dip (golden zone)** · 1–0 · **100% won**', text)
        self.assertIn('**🪞 Copy bot (dry run)** · 36–75 · **32% won**', text)

    def test_missing_branches_add_nothing(self):
        _, practice, _ = TB.meme_lines({}, {}, {}, {})
        self.assertFalse(any('Breakout' in l or 'Bonded' in l or 'Copy bot' in l for l in practice))
