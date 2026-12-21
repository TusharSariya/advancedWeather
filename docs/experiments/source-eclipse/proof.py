"""Offline archive eligibility proof."""
import json
from pathlib import Path
P=Path(__file__).parent
r=json.loads((P/'fixture.json').read_text())
def select(record,event):
    return record if record['event_id']==event and record['received'] and record['received']<='2027-01-10T00:00:00Z' and record['contact_type']=='shadow-outline' else None
assert select(r,'2024-04-08')==r
assert r['geometry']['type']=='Polygon'
assert r['geometry']['coordinates'][0][0]==r['geometry']['coordinates'][0][-1]
assert select(r,'2027-01-10') is None
for change in ({'received':None},{'received':'2027-01-10T00:10:00Z'},{'contact_type':'centreline'}):
    assert select(dict(r,**change),'2024-04-08') is None
def fallback(cache,event):
    return select(cache,event) if cache else None
assert fallback(r,'2024-04-08')==r
assert fallback(r,'2027-01-10') is None
assert fallback(None,'2024-04-08') is None
print('PASS event, polygon, contact type, cutoff, missing receipt and fallback')
