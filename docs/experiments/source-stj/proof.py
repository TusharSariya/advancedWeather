import json
from pathlib import Path
from datetime import datetime
if not __debug__:
    raise RuntimeError("Assertions required")
f=json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(s):
    return datetime.fromisoformat(s.replace('Z','+00:00'))
def select(rows,cutoff):
    eligible=[r for r in rows if r['kind']=='observation' and r['station']=='STJ' and r['component']=='X' and r['unit']=='nT' and r['value'] not in (None,9999,99999) and r['received'] and stamp(r['received'])<=stamp(cutoff)]
    return max(eligible,key=lambda r:r['revision'],default=None)
def fallback(status,cache,cutoff):
    assert status in (429,503)
    return select(cache,cutoff)
a,b=f['records']
cut=f['cutoff']
assert select([a,b],cut)==a and a['value']==20 and a['quality']=='provisional'
assert select([a,b],b['received'])==b
assert select([b,a],cut)==a
forecast=dict(a,kind='forecast',revision=9)
assert select([forecast,a],cut)==a
for change in ({'received':None},{'value':99999},{'value':9999},{'station':'OTT'},{'unit':'counts'}):
    assert select([dict(a,**change)],cut) is None
for status in (429,503):
    assert fallback(status,[a,b],cut)==a
    assert fallback(status,[b],cut) is None
assert 'sighting' not in a
print('PASS station, units, roles, revision, missing values, cutoff and fallback')
