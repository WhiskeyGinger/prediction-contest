import datetime as dt
import unittest

import scheduled as S

T = lambda *a: dt.datetime(*a, tzinfo=S.CT)


class Scheduled(unittest.TestCase):
    def test_reads_schedules_and_refuses_unclear_ones(self):
        self.assertEqual(S.parse('weekly', 'Monday', '9:00'), 'weekly mon 09:00')
        self.assertEqual(S.label('weekly mon 09:00'), 'every Monday at 9:00 AM Central')
        self.assertEqual(S.label(S.parse('daily', None, '18:30')), 'every day at 6:30 PM Central')
        for bad in (('weekly', 'someday', '9:00'), ('monthly', '31', '9:00'), ('daily', None, '25:00'), ('hourly', None, '9:00'), ('daily', None, '9 am')):
            self.assertIsNone(S.parse(*bad))

    def run_at(self, st, now, fail=False):
        sent, saves = [], []
        def send(c, t):
            self.assertTrue(saves, 'marked as done before sending')
            if fail: raise RuntimeError('x')
            sent.append((c, t))
        S.tick(st, now, send, lambda: saves.append(1), lambda *a: None)
        return sent

    def test_once_per_slot_never_twice_never_very_late(self):
        st = {}
        S.add(st, '7', 'Hi', 'weekly mon 09:00', T(2026, 12, 23, 18))
        self.assertEqual(self.run_at(st, T(2026, 12, 28, 8, 59)), [])
        self.assertEqual(self.run_at(st, T(2026, 12, 28, 9, 1)), [('7', 'Hi')])
        self.assertEqual(self.run_at(st, T(2026, 12, 28, 9, 2)), [])
        self.assertEqual(self.run_at(st, T(2027, 1, 4, 13)), [])
        self.assertEqual(self.run_at(st, T(2027, 1, 11, 10)), [('7', 'Hi')])
        self.assertEqual(self.run_at(st, T(2027, 1, 18, 9, 1), fail=True), [])
        self.assertEqual(self.run_at(st, T(2027, 1, 18, 9, 2)), [])

    def test_keeps_central_time_across_the_clock_change(self):
        st = {}
        S.add(st, '7', 'x', 'daily - 09:00', T(2027, 3, 13, 10))
        self.assertEqual(self.run_at(st, T(2027, 3, 14, 8, 59)), [])
        self.assertEqual(len(self.run_at(st, T(2027, 3, 14, 9, 0))), 1)

    def test_limit_and_numbers(self):
        st = {}
        for i in range(S.MAX): self.assertEqual(S.add(st, '7', 'x', 'daily - 09:00', T(2027, 1, 1)), i + 1)
        self.assertIsNone(S.add(st, '7', 'x', 'daily - 09:00', T(2027, 1, 1)))
        st['posts'].clear()
        self.assertEqual(S.add(st, '7', 'x', 'daily - 09:00', T(2027, 1, 1)), S.MAX + 1)
