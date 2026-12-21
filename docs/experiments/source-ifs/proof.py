"""Offline illustrative selection, no provider adapter."""
import json
from pathlib import Path
from datetime import datetime, timedelta

def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))

def select(rows, cutoff):
    eligible = [r for r in rows if r['model']=='ifs' and r['type']=='pf'
                and r['member']==7 and r['grid']=='0p25' and r['field']=='msl'
                and r['received'] is not None and stamp(r['received'])<=stamp(cutoff)]
    if not eligible:
        return []
    revision=max(r['revision'] for r in eligible)
    unique={}
    for r in eligible:
        if r['revision']!=revision:
            continue
        key=tuple(r[k] for k in ('model','run','lead','member','type','grid','field','revision'))
        if key in unique and unique[key]['value']!=r['value']:
            return []
        unique[key]=r
    return list(unique.values())

def fallback(status, cache, cutoff):
    if status not in ('unavailable','over_quota'):
        raise ValueError(status)
    return select(cache,cutoff)

if not __debug__:
    raise RuntimeError('Run without -O')
f=json.loads(Path(__file__).with_name('fixture.json').read_text())
a=f['record']; t=f['cutoff']
assert stamp(a['run'])+timedelta(hours=a['lead'])==stamp(t)
assert len(select([a,dict(a,route='azure')],t))==1
b=dict(a,received='2027-01-10T00:10:00Z',revision=2,value=100000)
assert select([a,b],t)==[a]
assert select([a,b],b['received'])==[b]
for change in ({'type':'fc'},{'model':'aifs'},{'member':None},{'received':None},{'grid':'0p1'}):
    assert select([dict(a,**change)],t)==[]
assert a['published'] is None
assert select([a,dict(a,value=90000)],t)==[]
for status in ('unavailable','over_quota'):
    assert fallback(status,[a,b],t)==[a]
    assert fallback(status,[dict(a,type='fc')],t)==[]
print('PASS member, six-hour lead, mirrors, conflicting copies, cutoff, unknown and fallback')
