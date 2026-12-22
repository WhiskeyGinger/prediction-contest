import datetime as dt
import unittest

import starter

C = starter.CENTRAL


def at(y, mo, d, h, mi):
    return dt.datetime(y, mo, d, h, mi, tzinfo=C)


def names(now):
    return sorted(j[0] for j in starter.due(now) if j[0] not in ('Personal assistant', 'Fantasy football', 'Whisk3y bot', 'Track record'))   # every slot, tested below


class Due(unittest.TestCase):
    def test_monday_slots(self):  # 2026-11-30 is a Monday
        self.assertEqual(names(at(2026, 11, 30, 10, 7)), ['Crunch time', 'Meme radar', "Pick'em polls"])
        self.assertEqual(names(at(2026, 11, 30, 10, 22)), ['Free games', 'Health check', 'Insider buys', "Pick'em polls"])
        self.assertEqual(names(at(2026, 11, 30, 9, 37)), ['Congress trades', "NFL pick'em"])
        self.assertEqual(names(at(2026, 11, 30, 10, 52)), ["Pick'em polls"])   # Kalshi pre-game on hold since 2026-12-20

    def test_weekend_skips_stock_scanners(self):
        self.assertEqual(names(at(2026, 11, 29, 10, 22)), ['Free games', 'Health check', "Pick'em polls"])
        self.assertEqual(names(at(2026, 11, 29, 9, 37)), ["NFL pick'em"])

    def test_night(self):
        self.assertEqual(names(at(2026, 11, 30, 3, 7)), ['Meme radar'])
        self.assertEqual(names(at(2026, 11, 30, 22, 52)), ["Pick'em polls"])

    def test_congress_odd_hours_only(self):
        self.assertNotIn('Congress trades', names(at(2026, 11, 30, 8, 37)))
        self.assertIn('Congress trades', names(at(2026, 11, 30, 17, 37)))

    def test_pregame_never_in_main_scan_window(self):
        for j in starter.JOBS:
            if j[1] == 'Kalshi-Formula-6':
                self.assertFalse(set(j[5]) & set(range(35, 46)))

    def test_free_games_every_two_hours(self):
        hits = [h for h in range(24) for m in (7, 22, 37, 52)
                if 'Free games' in [j[0] for j in starter.due(at(2026, 12, 16, h, m))]]
        self.assertEqual(hits, list(range(0, 24, 2)))

    def test_personal_assistant_in_every_slot(self):
        for h in range(24):
            for m in (7, 22, 37, 52):
                self.assertIn('Personal assistant', [j[0] for j in starter.due(at(2026, 12, 6, h, m))])

    def test_whisk3y_bot_in_every_slot(self):
        for h in range(24):
            for m in (7, 22, 37, 52):
                self.assertIn('Whisk3y bot', [j[0] for j in starter.due(at(2026, 12, 6, h, m))])

    def test_fantasy_every_slot_from_7am_to_10pm(self):
        due = lambda h, m: 'Fantasy football' in [j[0] for j in starter.due(at(2026, 12, 13, h, m))]
        self.assertTrue(all(due(h, m) for h in range(7, 23) for m in (7, 22, 37, 52)))
        self.assertFalse(due(6, 52) or due(23, 7) or due(2, 7))

    def test_cult_coins_on_time_with_one_backup(self):
        due = lambda h, m: 'Cult coins' in [j[0] for j in starter.due(at(2026, 12, 7, h, m))]
        self.assertTrue(due(9, 52) and due(11, 52))
        self.assertFalse(any(due(h, m) for h in range(24) for m in (7, 22, 37, 52) if (h, m) not in ((9, 52), (11, 52))))

    def test_utc_input_judged_in_central(self):
        self.assertIn('Crunch time', names(dt.datetime(2026, 12, 1, 1, 7, tzinfo=dt.timezone.utc)))  # 7:07 PM CST


class Main(unittest.TestCase):
    def test_missing_token(self):
        self.assertEqual(starter.main(token=''), 1)

    def test_dispatches_due_jobs(self):
        calls = []
        rc = starter.main(now=at(2026, 11, 30, 10, 52), token='t', mode='run',
                          call=lambda tok, m, r, f, b: calls.append((m, r, f, b)) or 204)
        self.assertEqual(rc, 0)
        self.assertEqual({c[2] for c in calls}, {'contest.yml', 'assistant.yml', 'fantasy.yml', 'whisk3y-bot.yml'})
        self.assertTrue(all(c[0] == 'POST' and c[3] == {'ref': 'main'} for c in calls))

    def test_crunch_not_started_while_one_is_running_or_queued(self):
        for busy, started in ((True, False), (False, True), (None, True)):   # None: GitHub unreadable, start anyway
            calls, asked = [], []
            rc = starter.main(now=at(2026, 11, 30, 10, 7), token='t', mode='run',
                              call=lambda tok, m, r, f, b: calls.append(f) or 204,
                              active=lambda tok, r, f: asked.append(f) or busy)
            self.assertEqual(rc, 0)
            self.assertEqual(asked, ['crunch.yml'])                          # only the watcher is checked
            self.assertEqual('crunch.yml' in calls, started)
            self.assertIn('contest.yml', calls)

    def test_failure_is_reported(self):
        rc = starter.main(now=at(2026, 11, 30, 10, 52), token='t', mode='run', call=lambda *a: 404)
        self.assertEqual(rc, 1)

    def test_check_mode_reads_only(self):
        calls = []
        rc = starter.main(token='t', mode='check', call=lambda tok, m, r, f, b: calls.append(m) or 200)
        self.assertEqual(rc, 0)
        self.assertEqual(set(calls), {'GET'})
        self.assertEqual(len(calls), len(starter.JOBS))


if __name__ == '__main__':
    unittest.main()
