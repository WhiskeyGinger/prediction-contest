"""📏 Source benchmark (API probe workflow, mode=bench; WHISK3Y Blueprint item 015). Read-only, free public endpoints only:
no keys, no Odds API calls (those cost credits). Each source is asked SAMPLES times, PAUSE seconds apart, and one
BENCH_JSON line reports per source: requests, errors (non-200 or timeout), rate-limited (429), p50/p95/max latency in ms
and the size of the last good answer (a rough check that it returned real data)."""
import json, os, time, urllib.request

SAMPLES = int(os.environ.get('SAMPLES') or 10)
PAUSE = float(os.environ.get('PAUSE') or 1.0)
SOL = 'So11111111111111111111111111111111111111112'
USDC = 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v'
SOURCES = [  # (name, url, POST body or None)
    ('Kalshi markets (public)', 'https://api.elections.kalshi.com/trade-api/v2/markets?limit=5&status=open', None),
    ('Polymarket Gamma', 'https://gamma-api.polymarket.com/markets?limit=5&active=true', None),
    ('Polymarket data-api v2', 'https://data-api.polymarket.com/v2/trades?limit=5', None),
    ('ESPN NFL scoreboard', 'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard', None),
    ('Open-Meteo ensemble', 'https://ensemble-api.open-meteo.com/v1/ensemble?latitude=41.88&longitude=-87.63&daily=temperature_2m_max&models=gfs_seamless', None),
    ('GeckoTerminal new pools', 'https://api.geckoterminal.com/api/v2/networks/solana/new_pools?page=1', None),
    ('DexScreener token', 'https://api.dexscreener.com/latest/dex/tokens/' + SOL, None),
    ('RugCheck summary', 'https://api.rugcheck.xyz/v1/tokens/%s/report/summary' % USDC, None),
    ('Jupiter price', 'https://lite-api.jup.ag/price/v3?ids=' + SOL, None),
    ('Solana public RPC', 'https://api.mainnet-beta.solana.com', {'jsonrpc': '2.0', 'id': 1, 'method': 'getSlot'}),
]


def pct(xs, p):
    if not xs: return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def hit(url, body, opener=urllib.request.urlopen, clock=time.time):
    t = clock()
    try:
        req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None,
                                     headers={'accept': 'application/json', 'content-type': 'application/json',
                                              'user-agent': 'whisk3y-bench/1.0'})
        with opener(req, timeout=20) as r:
            return r.status, round((clock() - t) * 1000), len(r.read())
    except urllib.error.HTTPError as e:
        return e.code, round((clock() - t) * 1000), 0
    except Exception:
        return 0, round((clock() - t) * 1000), 0


def bench(sources=SOURCES, samples=SAMPLES, pause=PAUSE, get=hit, sleep=time.sleep):
    out = []
    for name, url, body in sources:
        ms, codes, size = [], [], 0
        for i in range(samples):
            code, t, n = get(url, body)
            codes.append(code)
            if code == 200: ms.append(t); size = n
            if i < samples - 1: sleep(pause)
        out.append({'source': name, 'requests': samples, 'errors': sum(1 for c in codes if c != 200),
                    'rate_limited': codes.count(429), 'p50_ms': pct(ms, 0.5), 'p95_ms': pct(ms, 0.95),
                    'max_ms': max(ms) if ms else None, 'bytes': size, 'codes': sorted(set(codes))})
    return out


if __name__ == '__main__':
    rows = bench()
    for r in rows:
        print('%-26s %2d/%d ok  429s %d  p50 %s ms  p95 %s ms  %s bytes' % (
            r['source'], r['requests'] - r['errors'], r['requests'], r['rate_limited'], r['p50_ms'], r['p95_ms'], r['bytes']))
    print('BENCH_JSON ' + json.dumps({'taken_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'samples': SAMPLES,
                                      'pause_s': PAUSE, 'sources': rows}))
