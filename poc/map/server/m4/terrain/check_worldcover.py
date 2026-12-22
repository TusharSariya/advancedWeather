"""Offline real retained decoder checks and labelled synthetic negative cases."""
import io
import json
import struct
from unittest.mock import patch
from m4.terrain.worldcover import view, decode, Reader, CAMPAIGN_CACHE, Key

reader=Reader(CAMPAIGN_CACHE)
records={r['key']['field']:reader.get(Key(**r['key'])) for r in reader.catalogue(source='worldcover-470')}
for site in ('st-johns','whitbourne'):
    result=view(site)
    assert result['center']['mask']==1 and result['masked']==0
    assert sum(result['counts'].values())==401*401
    assert '80' in result['counts'] and '10' in result['counts'] # native water/land boundary
    assert result['ray'][0]['distanceM']==0 and result['ray'][-1]['distanceM']==1000
    assert result['ray'][-1]['row']<200 and result['ray'][-1]['col']==200
    assert view(site,90)['ray'][-1]['col']>200
    assert view(site,180)['ray'][-1]['row']>200
    assert view(site,270)['ray'][-1]['col']<200
    assert view(site,360)['ray']==result['ray']
    try:
        import numpy as np
    except ImportError:pass
    else:
        native=np.load(io.BytesIO(records[site]['payload']),allow_pickle=False)
        assert native.shape==(401,401)
        water=native['Map']==80
        assert np.any(water[:,1:] != water[:,:-1]) # actual adjacent water/land boundary
        assert dict(zip(*[list(map(int,x)) for x in np.unique(native['Map'],return_counts=True)]))=={int(k):v for k,v in result['counts'].items()}
        for c in view(site,73)['ray']:
            assert int(native['Map'][c['row'],c['col']])==c['code']
            assert float(native['Map_1'][c['row'],c['col']])==c['mask']
    print(site,result['center']['label'],result['counts'])

for bad in ('missing','truncated','masked','unknown','bad-mask'):
    def get(_self,key):
        rec=records[key.field]
        if key.field!='st-johns':return rec
        if bad=='missing':return None
        payload=bytearray(rec['payload']);offset=10+struct.unpack_from('<H',payload,8)[0]+(200*401+200)*5
        if bad=='truncated':payload.pop()
        if bad=='masked':struct.pack_into('<f',payload,offset+1,0)
        if bad=='unknown':payload[offset]=255
        if bad=='bad-mask':struct.pack_into('<f',payload,offset+1,float('nan'))
        return dict(rec,payload=bytes(payload))
    with patch.object(Reader,'get',get):
        if bad in ('masked','unknown'):
            assert view('st-johns')['center']['code'] is None
        else:
            try:view('st-johns')
            except ValueError:pass
            else:raise AssertionError(bad)
original_get=Reader.get
with patch.object(Reader,'get',lambda self,key: original_get(self,key,now=records[key.field]['expires']+1)):
    try:view('st-johns')
    except ValueError:pass
    else:raise AssertionError('expired record accepted')
for payload in (b'',b'\x93NUMPY\x02\x00',records['st-johns']['payload'][:-1]):
    try:decode(payload)
    except (ValueError,struct.error):pass
    else:raise AssertionError('malformed accepted')
for site,bearing in [('other',0),('st-johns',float('nan')),('st-johns',float('inf'))]:
    try:view(site,bearing)
    except ValueError:pass
    else:raise AssertionError('selection accepted')
print('PASS native class counts, water/land, true bearings, wrap, optional independent NumPy, synthetic missing/malformed/mask/unknown')
