"""Read retained NOAA guidance. Acquisition keys are partitions, never validity."""
import json
import math
import re
import time
from datetime import datetime, timezone, timedelta
from . import stamp

SOURCES = {'mag':'swpc-mag-468','wind':'swpc-wind-468','outlook':'swpc-outlook-468','threeDay':'swpc-three-day-bulletin'}
def iso(d):
    return d.isoformat().replace('+00:00','Z')
def issued(text):
    m=re.search(r'^:Issued: (.+) UTC$',text,re.M)
    return datetime.strptime(m[1],'%Y %b %d %H%M').replace(tzinfo=timezone.utc)
def bulletins(text, kind):
    issue=issued(text)
    bins=[]
    if kind=='outlook':
        for line in text.splitlines():
            m=re.fullmatch(r'(\d{4} \w{3} \d{2})\s+(\d+)\s+(\d+)\s+(\d+)',' '.join(line.split()))
            if m:
                date=datetime.strptime(m[1],'%Y %b %d').replace(tzinfo=timezone.utc)
                bins.append(dict(start=iso(date),end=iso(date+timedelta(days=1)),radioFlux=int(m[2]),aIndex=int(m[3]),kp=float(m[4])))
        if len(bins)!=27: raise ValueError('Incomplete outlook')
    else:
        header=re.search(r'^\s+((?:\w{3}\s+\d{1,2}\s+){2}\w{3}\s+\d{1,2})\s*$',text,re.M)
        dates=[]
        for month,day in re.findall(r'(\w{3})\s+(\d+)',header[1]):
            candidates=[datetime.strptime(f'{year} {month} {day}','%Y %b %d').replace(tzinfo=timezone.utc) for year in (issue.year-1,issue.year,issue.year+1)]
            dates.append(min(candidates,key=lambda d:abs((d-issue).total_seconds())))
        for line in text.splitlines():
            m=re.match(r'^(\d{2})-(\d{2})UT\s+(.+)$',line)
            if not m:continue
            if int(m[1]) not in range(0,24,3) or int(m[2]) != (int(m[1])+3)%24:raise ValueError('Invalid bin hours')
            values=re.findall(r'(\d+\.\d+)(?:\s+\((G\d)\))?',m[3])
            if len(values)!=3:raise ValueError('Incomplete Kp row')
            for date,(kp,scale) in zip(dates,values):
                start=date+timedelta(hours=int(m[1]))
                bins.append(dict(start=iso(start),end=iso(start+timedelta(hours=3)),kp=float(kp),scale=scale or None))
        if len(bins)!=24:raise ValueError('Incomplete Kp bulletin')
    bins.sort(key=lambda b:b['start'])
    if any(stamp(a['end'])!=stamp(b['start']) for a,b in zip(bins,bins[1:])):raise ValueError('Discontinuous or duplicate bins')
    if any(not 0<=b['kp']<=9 for b in bins):raise ValueError('Kp range')
    return iso(issue),bins

def guidance(cache, cutoff, target, *, now=None):
    now=time.time() if now is None else now
    c,t=stamp(cutoff),stamp(target)
    if c>now:raise ValueError('Future cutoff')
    result=dict(cutoff=cutoff,target=target,sourceRequests=0,products={},pairs=[])
    raw={}
    for kind,source in SOURCES.items():
        p=dict(status='unavailable',reason='Missing, expired or received after cutoff')
        result['products'][kind]=p
        records=cache.versions(source=source,region='global',valid='2026-12-22T00:00:00Z',cutoff=cutoff,now=now) if cache else []
        if not records:continue
        r=records[0]
        try:
            if stamp(r['receipt'])>c or r['expires']<=now:continue
            p.update(receipt=r['receipt'],digest=r['digest'],expires=r['expires'],source=source,attribution='NOAA/NWS Space Weather Prediction Center')
            if kind in ('mag','wind'):
                data=json.loads(r['payload'])
                if not isinstance(data,list):raise ValueError()
                accepted={}
                duplicates=set()
                for row in data:
                    if row.get('active') is not True:continue
                    date=row['time_tag']+'Z' if not re.search(r'(Z|[+-]\d\d:\d\d)$',row['time_tag']) else row['time_tag']
                    when=stamp(date)
                    if when>min(c,t):continue
                    key=(date,row['source'])
                    if key in accepted or key in duplicates:
                        accepted.pop(key,None);duplicates.add(key);continue
                    fields=['bt','bz_gsm'] if kind=='mag' else ['proton_speed','proton_density','proton_temperature']
                    values={f:row.get(f) for f in fields}
                    if any(v is not None and (type(v) not in (int,float) or not math.isfinite(v)) for v in values.values()):raise ValueError()
                    flags={k:v for k,v in row.items() if k.endswith('_flag') or k=='overall_quality'}
                    accepted[key]=dict(utc=date,source=row['source'],values=values,flags=flags,ageMinutes=(t-when)/60)
                raw[kind]=accepted
                p.update(status='retained measurements',reason='Active native records, quality flags retained',sampleCount=len(accepted),duplicateKeysExcluded=len(duplicates))
            else:
                issue,bins=bulletins(r['payload'].decode('ascii'),kind)
                if stamp(issue)>c:raise ValueError('Future issue')
                p.update(status='retained guidance',reason='Planetary guidance, local visibility unknown',issued=issue,bins=bins,selected=next((b for b in bins if stamp(b['start'])<=t<stamp(b['end'])),None))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError):
            p.update(status='unavailable',reason='Malformed or temporally invalid native product')
    if 'mag' in raw and 'wind' in raw:
        keys=sorted(raw['mag'].keys() & raw['wind'].keys(),reverse=True)
        result['pairs']=[dict(utc=k[0],source=k[1],mag=raw['mag'][k],wind=raw['wind'][k]) for k in keys[:240]]
        result['pairCount']=len(keys)
        result['unpairedCount']=len(raw['mag'].keys() ^ raw['wind'].keys())
    return result
