"""Offline replay of explicitly enumerated campaign objects; no acquisition fallback."""
from dataclasses import replace
import json
from . import plan, key, decode, campaign_cache

def replay(cache=None):
    cache = cache or campaign_cache()
    frames, gaps, total = [], [], 0
    for item in plan():
        raw = cache.get(key(item))
        if raw is None:
            gaps.append(dict(field=item['field'],lead=item['lead'],status='missing-or-expired'))
            continue
        total += len(raw['payload'])
        try:
            qualified = decode(raw['payload'],item)
        except ValueError:
            gaps.append(dict(field=item['field'],lead=item['lead'],status='quarantined-unqualified-metadata'))
            continue
        frames.append(dict(field=item['field'],lead=item['lead'],receipt=raw['receipt'],digest=raw['digest'],bytes=len(raw['payload']),**qualified))
    return dict(source='HRDPS',synthetic=False,frames=frames,gaps=gaps,bytes=total,complete=not gaps)

def project(cache=None):
    """Explicit operator write only. Preserve source receipt, never fabricate availability."""
    # Cache.acquire records new complete local projection receipt, while payload
    # carries original capture receipt separately. Historical cutoff stays conservative.
    cache = cache or campaign_cache()
    report = replay(cache)
    for frame in report['frames']:
        item = next(i for i in plan() if i['field']==frame['field'] and i['lead']==frame['lead'])
        original=cache.get(key(item))
        payload=dict(units={'TMP':'K','DPT':'K','RH':'%','WIND':'m/s'}[item['field']],cells=[dict(index=p['index'],lat=p['lat'],lon=p['lon'],value=p['value']) for p in frame['points'].values()],sites={n:p['index'] for n,p in frame['points'].items()},sourceReceipt=original['receipt'])
        derived=replace(key(item),source='hrdps',region='public-town-cells',revision='m4-weather-v1')
        cache.acquire(derived,rights={**original['rights'],'display_schema':'m4-weather-v1'},expires=original['expires'],fetch=lambda p=payload:json.dumps(p).encode())
    return report

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',action='store_true',help='Explicit operator cache write; default read-only')
    args=parser.parse_args()
    print(json.dumps(project() if args.project else replay(),indent=2))
