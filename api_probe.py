"""Read-only API probe (api-probe.yml): WHISK3Y Worker /health + free data API samples. No secrets, no writes."""
import json, os, time, urllib.request
def get(url, n=1500, post=None):
    t = time.time()
    try:
        req = urllib.request.Request(url, data=json.dumps(post).encode() if post else None,
            headers={'accept': 'application/json', 'content-type': 'application/json', 'user-agent': 'whisk3y-probe/1.0'})
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read().decode(); code = r.status
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]; code = e.code
    except Exception as e:
        body = repr(e); code = 0
    print('\n=== %s  %s  %d ms' % (code, url.split('?')[0], (time.time() - t) * 1000))
    print(body[:n])
    try: return json.loads(body)
    except Exception: return None
for w in ['whisk3y-pump-scanner', 'whisk3y-alpha-monitor', 'whisk3y-ultimate-meme', 'whisk3y-live-feed', 'whisk3y-scanner-health']:
    get('https://%s.sphelps693.workers.dev/health' % w, 2500)
G = 'https://api.geckoterminal.com/api/v2/networks/solana'
pools = get(G + '/dexes/pump-fun/pools?page=1&sort=h24_tx_count_desc', 2500)
newp = get(G + '/new_pools?page=1', 1200)
mint = os.environ.get('MINT') or ''
pool = None
if pools and pools.get('data'):
    p = pools['data'][0]; pool = p['attributes']['address']
    mint = mint or p['relationships']['base_token']['data']['id'].split('solana_')[-1]
if mint:
    tp = get(G + '/tokens/%s/pools?page=1' % mint, 1500)
    if tp and tp.get('data'): pool = tp['data'][0]['attributes']['address']
if pool:
    get(G + '/pools/%s/trades' % pool, 3000)
get('https://lite-api.jup.ag/price/v3?ids=So11111111111111111111111111111111111111112', 600)
if mint:
    get('https://lite-api.jup.ag/swap/v1/quote?inputMint=%s&outputMint=So11111111111111111111111111111111111111112&amount=1000000000&slippageBps=500' % mint, 1500)
get('https://api.mainnet-beta.solana.com', 800, {'jsonrpc': '2.0', 'id': 1, 'method': 'getTokenLargestAccounts', 'params': [mint or 'So11111111111111111111111111111111111111112']})
