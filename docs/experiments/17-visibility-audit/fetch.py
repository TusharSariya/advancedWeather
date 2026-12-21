"""Explicit opt-in public audit: 13 requests, 3 MB/page, no raw retention."""
import csv,json,urllib.request,concurrent.futures
from datetime import datetime,timezone
from pathlib import Path
from proof import count,HERE

def visibility_gaps(rows):
    from datetime import timedelta
    start=datetime(2026,11,1)
    missing=[];unusable=[]
    for h in range(720):
        t=(start+timedelta(hours=h)).isoformat()+'Z'
        slot=[r for r in rows if r['utc']==t]
        if not slot:
            missing.append(t)
        elif count(slot)['qc_usable']==0:
            unusable.append(t)
    return dict(missing_observation_utc=missing, present_but_unusable_visibility_utc=unusable,
                all_unusable_visibility_utc=sorted(missing+unusable))

def fetch(b):
    request_started=datetime.now(timezone.utc).isoformat()
    with urllib.request.urlopen(b['source_url'],timeout=30) as response:
        raw=response.read(3000001)
    if len(raw)>3000000: raise ValueError('byte bound')
    d=json.loads(raw)
    if any(l.get('rel')=='next' for l in d['links']):raise ValueError('pagination exceeds one-page budget')
    if d['numberReturned']!=len(d['features']) or d['numberMatched']!=len(d['features']):raise ValueError('incomplete page')
    rows=[];flags={};missing=[]
    for item in d['features']:
        p=item['properties']
        if str(p['CLIMATE_IDENTIFIER'])!=b['climate_id']:raise ValueError('wrong station')
        t=p['UTC_DATE']+'Z'
        flag=json.dumps([p.get('VISIBILITY_FLAG'),p.get('FLAG')])
        if '2026-11-01'<=t<'2026-12-01':flags[flag]=flags.get(flag,0)+1
        rows.append(dict(station=b['climate_id'],utc=t,value=p['VISIBILITY'],flag='' if flag=='[null, null]' else flag))
    result=count(rows)
    from datetime import timedelta
    observed={r['utc'] for r in rows}
    start=datetime(2026,11,1)
    missing=[(start+timedelta(hours=h)).isoformat()+'Z' for h in range(720) if (start+timedelta(hours=h)).isoformat()+'Z' not in observed]
    gaps=visibility_gaps(rows)
    receipt=datetime.now(timezone.utc).isoformat()
    return dict(climate_id=b['climate_id'],request_started=request_started,received={'state':'known','utc':receipt,'evidence':'complete response read and validated by fetch.py; this retrieval only'},visibility_gaps=gaps,source_timestamp=d.get('timeStamp'),bytes=len(raw),flags=flags,missing_utc=missing,counts=result,source_url=b['source_url'],issued={'state':'unknown'},published={'state':'unknown'},revision={'state':'unknown'},role='retrospective_outcome_only')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='New JSON path outside the repository; never overwritten')
    output=parser.parse_args().output.resolve()
    repository=HERE.parents[2]
    if output == repository or repository in output.parents:
        parser.error('output must be outside the repository')
    if output.exists():
        parser.error('output already exists')
    baseline=list(csv.DictReader((HERE/'baseline-2026-12-21.csv').open()))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(fetch,baseline))
    with output.open('x') as handle:
        handle.write(json.dumps(results,indent=2)+'\n')
    print([(r['climate_id'],r['counts']) for r in results])
