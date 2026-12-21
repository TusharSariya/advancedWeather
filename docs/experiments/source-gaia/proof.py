"""Synthetic replay and selected CSV preservation."""
import csv, io, json
from pathlib import Path
P=Path(__file__).parent
def read(text):
    rows=list(csv.DictReader(io.StringIO(text)))
    for r in rows:
        r['source_id']=int(r['source_id'])
        for k in ('ref_epoch','ra','dec','pmra','pmdec','phot_g_mean_mag','bp_rp'):
            r[k]=float(r[k]) if r[k] else None
    return rows
def select(r,release='DR3',cutoff='2027-01-10T00:00:00Z',available=True):
    if not available or r['release']!=release or not r['received'] or r['received']>cutoff:return None
    return read(r['csv'])
r=json.loads((P/'fixture.json').read_text())
rows=select(r)
assert rows[0]['phot_g_mean_mag']==12.5 and rows[0]['pmra']==7.2
assert rows[0]['bp_rp'] is None and rows[0]['source_id']==123456789012345678
for patch in ({'release':'DR2'},{'received':None},{'received':'2027-01-10T00:10:00Z'}):
    assert select(dict(r,**patch)) is None
assert select(r,available=False) is None
try:read(r['csv'].replace('7.2','invalid'))
except ValueError:pass
else:raise AssertionError('bad motion accepted')
print('PASS magnitude, motion, integer identity, missing colour, release, late/unknown receipt, outage and malformed value')
