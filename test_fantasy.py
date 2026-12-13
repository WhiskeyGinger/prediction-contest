import datetime as dt
import unittest

import fantasy as F

NOW = dt.datetime(2026, 12, 8, 15, 0, tzinfo=dt.timezone.utc)          # Tuesday 9 AM Central


def game(week, day, time, away, home, home_score=''):
    return {'season': '2026', 'game_type': 'REG', 'week': str(week), 'gameday': day, 'gametime': time,
            'away_team': away, 'home_team': home, 'home_score': home_score}


GAMES = [game(13, '2026-12-06', '13:00', 'DAL', 'NYG', '20'), game(14, '2026-12-13', '13:00', 'NYG', 'DAL'),
         game(15, '2026-12-20', '13:00', 'DAL', 'PHI'), game(16, '2026-12-27', '13:00', 'NYG', 'PHI'),
         game(17, '2027-01-03', '13:00', 'PHI', 'DAL')]


def stat(name, team, pos, week, ppr, targets=0, carries=0, opp='NYG'):
    return {'player_display_name': name, 'team': team, 'position': pos, 'season': '2026', 'season_type': 'REG',
            'week': str(week), 'fantasy_points_ppr': str(ppr), 'targets': str(targets), 'carries': str(carries),
            'target_share': '0.1', 'opponent_team': opp, 'player_id': name}


def snap(name, team, week, pct):
    return {'player': name, 'team': team, 'season': '2026', 'game_type': 'REG', 'week': str(week), 'offense_pct': str(pct)}


class Basics(unittest.TestCase):
    def test_names_match_across_sources(self):
        self.assertEqual(F.norm("Amon-Ra St. Brown Jr."), 'amon ra st brown')
        self.assertEqual(F.norm("Ja'Marr Chase"), 'jamarr chase')
        self.assertEqual(F.team('LA'), 'LAR')

    def test_upcoming_week_and_season(self):
        season, gs = F.season_games(GAMES, NOW)
        self.assertEqual((season, F.upcoming_week(gs, NOW)), (2026, 14))

    def test_waiver_columns_are_this_weeks(self):
        it = lambda t, d='Mon, 07 Dec 2026 12:00:00 GMT': {'title': t, 'date': d}
        self.assertTrue(F.is_waiver_column(it('Waiver Wire Pickups: Week 14'), 14, NOW))
        self.assertFalse(F.is_waiver_column(it('Waiver Wire Pickups: Week 13'), 14, NOW))
        self.assertFalse(F.is_waiver_column(it('Week 14 start/sit'), 14, NOW))
        self.assertFalse(F.is_waiver_column(it('NBA waiver wire week 14'), 14, NOW))
        self.assertFalse(F.is_waiver_column(it('Waiver wire targets', 'Mon, 23 Nov 2026 12:00:00 GMT'), 14, NOW))

    def test_bing_links_unwrapped_and_rss_read(self):
        self.assertEqual(F.real_link('http://www.bing.com/news/apiclick.aspx?ref=x&url=https%3a%2f%2fsite.com%2fa&c=1'), 'https://site.com/a')
        xml = b'<rss><channel><item><title>Week 14 waiver wire</title><link>https://a.com/x</link><pubDate>Mon, 07 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(F.rss_items(xml)[0]['link'], 'https://a.com/x')
        self.assertEqual(F.rss_items(xml)[0]['date'], 'Mon, 07 Dec 2026 12:00:00 GMT')

    def test_outlet_names_and_domains_merge(self):
        cols = [{'outlet': F.outlet({'link': 'https://www.fantasypros.com/2026/12/x'})},
                {'outlet': F.outlet({'link': 'https://news.google.com/rss/articles/x', 'source': 'FantasyPros'})},
                {'outlet': F.outlet({'link': 'https://sports.yahoo.com/x'})},
                {'outlet': F.outlet({'link': 'https://news.google.com/rss/articles/y', 'source': 'Yahoo Sports'})}]
        self.assertEqual(sorted({c['outlet'] for c in F.merge_outlets(cols)}), ['fantasypros', 'yahoo'])

    def test_each_outlet_counts_once(self):
        cols = [{'outlet': 'a.com', 'text': 'Add Josh Downs now. Josh Downs again.'},
                {'outlet': 'a.com', 'text': 'Josh Downs'}, {'outlet': 'b.com', 'text': 'Josh Downs, Max Klare'}]
        m = F.mentions(cols, {'josh downs', 'max klare', 'downs'})
        self.assertEqual(m['josh downs'], {'a.com', 'b.com'})
        self.assertEqual(m['max klare'], {'b.com'})
        self.assertNotIn('downs', m)                                    # one-word names never count


class Board(unittest.TestCase):
    def setUp(self):
        self.stats = [stat('Josh Downs', 'KC', 'WR', w, p, t) for w, p, t in ((11, 5, 3), (12, 6, 4), (13, 17, 10))]
        self.stats += [stat('Star Guy', 'KC', 'WR', w, 25, 12) for w in (11, 12, 13)]
        self.snaps = [snap('Josh Downs', 'KC', w, p) for w, p in ((11, 0.30), (12, 0.25), (13, 0.70))]
        self.use = F.usage(self.stats, self.snaps, 2026)

    def test_usage_trend_and_jump(self):
        t = F.trend(self.use[('josh downs', 'KC')], 13)
        self.assertEqual((t['snap_before'], t['snap'], t['targets_list']), (28, 70, [3, 4, 10]))
        self.assertTrue(F.jumping(t))

    def test_rostered_players_never_listed_and_experts_rank_first(self):
        owned = {'josh downs': (22.0, 9.0), 'star guy': (99.0, 0.0)}
        rows = F.candidates(self.use, {}, owned, [], {'josh downs': {'a', 'b', 'c'}, 'star guy': {'a'}}, 13, {})
        self.assertEqual([r['name'] for r in rows], ['Josh Downs'])
        board = F.waiver_board(rows, 14, 4, 'test')
        self.assertIn('on **3 of 4** expert lists', board['description'])
        self.assertIn('Add everywhere', board['description'])
        self.assertIn('snaps 28% → 70%', board['description'])

    def test_without_espn_stars_are_still_skipped(self):
        rows = F.candidates(self.use, {}, {}, [], {'star guy': {'a', 'b'}}, 13, {})
        self.assertNotIn('Star Guy', [r['name'] for r in rows])

    def test_playoff_schedule_ranks(self):
        stats = [stat('A', 'DAL', 'RB', 13, 30, opp='NYG'), stat('B', 'NYG', 'RB', 13, 5, opp='DAL')]
        per, ranks = F.allowed(stats, 2026)
        self.assertEqual(ranks[('NYG', 'RB')], 1)                     # NYG allowed the most to RBs
        _, gs = F.season_games(GAMES, NOW)
        s = F.playoff_schedules(gs, ranks, [15, 16, 17])
        self.assertEqual([g[2] for g in s[('DAL', 'RB')]['games']], ['PHI', 'BYE', 'PHI'])
        self.assertIn('🗓️', F.schedule_board(s, [15, 16, 17])['title'])


class Alerts(unittest.TestCase):
    def test_new_outs_alerted_once_with_backup(self):
        now = dt.datetime(2026, 12, 13, 17, 0, tzinfo=dt.timezone.utc)   # 1 h before the 1 PM ET kickoff
        _, gs = F.season_games(GAMES, now)
        use = F.usage([stat('Lead Back', 'DAL', 'RB', 13, 15, carries=18), stat('Q Guy', 'NYG', 'WR', 13, 12)], [], 2026)
        players = {'1': {'full_name': 'Lead Back', 'position': 'RB', 'team': 'DAL', 'injury_status': 'Out', 'search_rank': 40},
                   '2': {'full_name': 'Next Back', 'position': 'RB', 'team': 'DAL', 'injury_status': None, 'depth_chart_order': 2, 'search_rank': 150},
                   '3': {'full_name': 'Q Guy', 'position': 'WR', 'team': 'NYG', 'injury_status': 'Questionable', 'search_rank': 90},
                   '4': {'full_name': 'Long IR', 'position': 'WR', 'team': 'NYG', 'injury_status': 'Out', 'search_rank': 30}}
        state = {}
        msgs = F.inactive_alerts(gs, players, use, 13, now, state)
        self.assertEqual(len(msgs), 1)
        d = msgs[0]['description']
        self.assertIn('**Lead Back** (RB, DAL) is **OUT** → next up: **Next Back**', d)
        self.assertIn('Game-time decisions', d)
        self.assertNotIn('Long IR', d)                                  # hasn't played lately: old news
        self.assertEqual(F.inactive_alerts(gs, players, use, 13, now, state), [])   # nothing new: no second post

    def test_no_alerts_far_from_kickoff(self):
        _, gs = F.season_games(GAMES, NOW)
        self.assertEqual(F.alert_slots(gs, NOW), {})


class Schedule(unittest.TestCase):
    def test_board_tuesday_once_per_week(self):
        self.assertTrue(F.board_due(NOW, 14, {}, 'run'))
        self.assertFalse(F.board_due(NOW, 14, {'board_week': 14}, 'run'))
        self.assertFalse(F.board_due(NOW - dt.timedelta(hours=2), 14, {}, 'run'))      # 7 AM: too early
        self.assertTrue(F.board_due(NOW, 14, {'board_week': 14}, 'now'))


class Discord(unittest.TestCase):
    def test_ping_only_on_board_and_new_outs(self):
        m = F.payload({'title': 'x', '_ping': True, '_card': '<html>'}, '42')
        self.assertEqual(m['content'], '<@&42>'); self.assertEqual(m['allowed_mentions']['roles'], ['42'])
        self.assertNotIn('_card', m['embeds'][0])
        self.assertNotIn('content', F.payload({'title': 'schedule'}, '42'))

    def test_role_made_once_and_given_to_owner(self):
        calls = []
        def api(method, path, body=None):
            calls.append((method, path))
            if path.endswith('/roles') and method == 'GET': return [{'id': '1', 'name': '@everyone'}]
            if path.endswith('/roles') and method == 'POST': return {'id': '77'}
            return {}
        state = {}
        self.assertEqual(F.ping_role({'OWNER_ID': '9'}, state, (api, 'g', [])), '77')
        self.assertIn(('PUT', '/guilds/g/members/9/roles/77'), calls)
        calls.clear()
        def api2(method, path, body=None):
            calls.append((method, path)); return [{'id': '77', 'name': '🔔 Fantasy Football'}] if method == 'GET' else {}
        self.assertEqual(F.ping_role({'OWNER_ID': '9'}, state, (api2, 'g', [])), '77')
        self.assertEqual(calls, [('GET', '/guilds/g/roles')])            # no second role, no second hand-out
        self.assertEqual(F.ping_role({'FANTASY_ROLE_ID': '5'}, {}, None), '5')

    def test_text_fallback_when_no_picture(self):
        sent = []
        class R:
            status = 204
            def __enter__(self): return self
            def __exit__(self, *a): return False
        ok = F.post('https://x.invalid/h', {'title': 't', 'description': 'd', '_card': '<html>'}, None,
                    opener=lambda req, timeout=None: sent.append(req) or R(), cards=False)
        self.assertTrue(ok); self.assertEqual(len(sent), 1)

    def test_cards_build(self):
        r = {'name': 'Sean Tucker', 'pos': 'RB', 'team': 'TB', 'experts': ['a'], 'owned': (5.0, 1.0), 'add_rank': 5}
        self.assertIn('Sean Tucker', F.waiver_card([r], 14, 9))
        h = F.alert_card([({'full_name': 'A B', 'position': 'RB', 'team': 'TB'}, 'Out', 'C D')], '12 PM')
        self.assertIn('next up: C D', h); self.assertEqual(F._card_height(h), 382)

if __name__ == '__main__':
    unittest.main()
