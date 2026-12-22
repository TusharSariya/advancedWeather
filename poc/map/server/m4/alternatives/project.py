"""Root operator CLI: derive local JSON once, no provider calls."""
import json
import hashlib
import re
from pathlib import Path
from dataclasses import replace
from m4.cache import campaign_cache, Key
from .decode import decode

KEY=Key('ecmwf-ifs','2026-12-22T00:00:00Z','2026-12-23T00:00:00Z','dec22-00-oper-fc','control','tcc','sfc','regular_ll_0p25','two-public-anchors')

def project():
    cache=campaign_cache()
    raw=cache.get(KEY)
    if raw is None: raise ValueError('verified capture missing')
    points=decode(raw['payload'])
    root=Path(__file__).resolve().parents[5]
    source=root/'docs/experiments/m3/demo/comparisons.json'
    note=root/'docs/experiments/m3/demo/README.md'
    if hashlib.sha256(source.read_bytes()).hexdigest() != '0f3730417ad6103af06db04b14c7ce32b0a26c332072b0c24bf94b7baae89ee7':
        raise ValueError('M3 comparison changed')
    if hashlib.sha256(note.read_bytes()).hexdigest() != '5a91d270df920604c7a457a56870dbbda9ad869c566f479ce5db18a2250c8aaf':
        raise ValueError('M3 provenance changed')
    receipt_match=re.search(r'complete receipt is\s+(\S+)Z',note.read_text())
    if receipt_match is None: raise ValueError('M3 receipt missing')
    baseline={}
    for site,native,index in [('st-johns','stjohns',2552475),('whitbourne','whitbourne',2494042)]:
        rows=[r for r in json.loads(source.read_bytes()) if r['site']==native and r['validUtc']==KEY.valid]
        if len(rows)!=1 or rows[0]['index']!=index or not 0 <= rows[0]['value'] <= 100:
            raise ValueError('M3 native frame mismatch')
        baseline[site]=rows[0]['value']
    for p in points:
        p['hrdpsReference']=baseline[p['site']]
        p['differencePoints']=p['value']-baseline[p['site']]
    result=dict(rawDigest=raw['digest'],rawKey=KEY.normalized(),status='retained-capture',valid=KEY.valid,initialization=KEY.initialization,
                release=None,receipt=raw['receipt'],member='control',points=points,
                hrdpsReceipt=receipt_match[1]+'Z', hrdpsCitation='docs/experiments/m3/demo/comparisons.json (pinned SHA-256)',
                nativeLevel='IFS entireAtmosphere level 0; index category sfc; HRDPS total-cloud reference',
                attribution='Adapted from ECMWF IFS forecast data, CC BY 4.0',
                limitation='One shared hour, nearest cells on different grids; no forecast skill or historical release verification.')
    regional={**result,'regional':decode(raw['payload'],regional=True),'spacingDegrees':0.25}
    cache.acquire(replace(KEY,field='tcc-regional'),rights=raw['rights'],expires=raw['expires'],
                  fetch=lambda:json.dumps(regional,allow_nan=False).encode())
    return cache.acquire(replace(KEY,field='tcc-points'),rights=raw['rights'],expires=raw['expires'],
                         fetch=lambda: json.dumps(result,allow_nan=False).encode())

if __name__=='__main__':
    result=project()
    print(json.dumps({'digest':result['digest'],'bytes':len(result['payload'])}))
