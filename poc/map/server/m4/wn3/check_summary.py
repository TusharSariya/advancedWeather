"""Local real retained comparison. Never prints provider values."""
import io
import json
import numpy as np
from m4.cache import campaign_cache, Key
from .summary import decode, view, FIELDS, STATS
cache=campaign_cache()
entries=cache.catalogue(source='wn3-access-460')
for h in range(24,28):
    key=next(r['key'] for r in entries if r['key']['field']=='summary-'+str(h))
    record=cache.get(Key(**key))
    payload=record['payload']
    native=np.load(io.BytesIO(payload),allow_pickle=False)
    decoded=decode(payload)
    for f in FIELDS:
        for stat in STATS:
            band=f+'_'+stat
            result=view('2026-12-23T'+str(h-24).zfill(2)+':00:00Z',f,stat)
            assert result['status']=='available' and len(result['cells'])==546
            for cell in result['cells']:
                y,x=divmod(cell['index'],26)
                expected=float(native[band][y,x])
                mask=float(native[band+'_1'][y,x])
                if not mask or not np.isfinite(expected):
                    assert cell['value'] is None
                else:
                    if f.endswith('cloud_cover'):expected*=100
                    assert cell['value']==expected
    for bad in (payload[:-1],payload+b'x',b'bad'+payload[3:]):
        try:decode(bad)
        except ValueError:pass
        else:raise AssertionError('malformed array admitted')
assert view('2026-12-24T00:00:00Z',FIELDS[0],'mean')['status']=='unavailable'
print('PASS four hours, eight fields, four summaries, all native cells and masks, malformed arrays and missing time')

from unittest.mock import patch
import copy
class Corrupt:
    def __init__(self, change): self.change=change
    def catalogue(self, **kw): return cache.catalogue(**kw)
    def get(self, key):
        record=copy.deepcopy(cache.get(key))
        return self.change(record,key)
def wrong_end(record,key):
    if key.field.startswith('meta-'):
        j=json.loads(record['payload'])
        j['properties']['end_time']='2000-01-01T00:00:00Z'
        record['payload']=json.dumps(j).encode()
    return record
def wrong_rights(record,key):
    record['rights']['attribution']='unrelated'
    return record
def wrong_receipt(record,key):
    record['receipt']='2100-01-01T00:00:00Z'
    return record
for change in (wrong_end,wrong_rights,wrong_receipt):
    with patch('m4.wn3.summary.campaign_cache',return_value=Corrupt(change)):
        assert view('2026-12-23T00:00:00Z',FIELDS[0],'mean')['status']=='unavailable'
print('PASS mismatched validity, attribution and future receipt rejected')
