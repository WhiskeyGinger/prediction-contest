import unittest
import api_bench as B


class Bench(unittest.TestCase):
    def test_percentiles_errors_and_429s(self):
        seq = iter([(200, 100, 50), (200, 300, 60), (429, 20, 0), (200, 200, 70)])
        rows = B.bench([('X', 'u', None)], samples=4, pause=0, get=lambda u, b: next(seq), sleep=lambda s: None)
        r = rows[0]
        self.assertEqual((r['errors'], r['rate_limited'], r['p50_ms'], r['p95_ms'], r['max_ms'], r['bytes']), (1, 1, 200, 300, 300, 70))
        self.assertEqual(r['codes'], [200, 429])

    def test_all_failures(self):
        rows = B.bench([('X', 'u', None)], samples=2, pause=0, get=lambda u, b: (0, 5, 0), sleep=lambda s: None)
        self.assertEqual((rows[0]['p50_ms'], rows[0]['errors']), (None, 2))

    def test_no_paid_or_keyed_sources(self):
        for name, url, _ in B.SOURCES:
            self.assertNotIn('the-odds-api', url); self.assertNotIn('api-key', url); self.assertNotIn('apiKey', url)


if __name__ == '__main__':
    unittest.main()
