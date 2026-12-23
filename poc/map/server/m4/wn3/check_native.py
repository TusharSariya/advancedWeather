"""Private retained data comparison. Output contains no forecast values."""
import copy
import json
import struct
from datetime import datetime, timedelta
from unittest.mock import patch

import numpy as np
import blosc2
from .native import NativeReader, campaign_cache, extract_native, projection
from . import summary
from .trajectories import TrajectoryIndex
base = campaign_cache()
r = extract_native(base)
p = projection(r)
for field,a in r['arrays'].items():
    second=blosc2.decompress(r['compressed'][field])
    values=np.array([v[0] for v in struct.iter_unpack('<f',second)]).reshape(64,3,45,45)
    assert np.array_equal(a,values,equal_nan=True)
    for site,(y,x) in r['sites'].items():
        assert np.isfinite(a[:,:,y,x]).all()
    for site,cell_index in [('st-johns',252),('whitbourne',295)]:
        y,x=r['sites'][site]
        for member in range(64):
            for hour in range(3):
                assert p['fields'][field][member][hour][cell_index]==float(a[member,hour,y,x])
    for hour,lead in enumerate(r['leads']):
        valid=(datetime.fromisoformat(r['initialization']) + timedelta(hours=lead)).isoformat()
        with patch.object(summary, 'campaign_cache', return_value=base):
            mean_view = summary.view(valid, field, 'mean')
        assert mean_view['status']=='available'
        for cell in mean_view['cells']:
            i=cell['index']
            native=[p['fields'][field][member][hour][i] for member in range(64)]
            if None in native or cell['value'] is None:continue
            mean=float(np.mean(np.array(native,dtype=np.float32)))
            if field.endswith('cloud_cover'):mean*=100
            assert np.isclose(mean,cell['value'],rtol=2e-5,atol=2e-5),'summary disagreement'
assert all(p['fields'][f][0][0][0] is None for f in p['fields'])
init_index = NativeReader(r['initialization'], base).init_index
class BadCache:
    def __init__(self,mode):self.mode=mode
    def catalogue(self,**kwargs):
        rows=base.catalogue(**kwargs)
        if self.mode=='missing':rows=[x for x in rows if 'total_cloud_cover/' not in x['key']['field']]
        return rows
    def get(self,key):
        rec=copy.deepcopy(base.get(key))
        if key.field.endswith('-suffix') and self.mode=='checksum':
            rec['payload']=rec['payload'][:-1]+bytes([rec['payload'][-1]^1])
        if '-inner-' in key.field and self.mode=='generation':rec['key']['revision']='wrong'
        from numcodecs import Zstd
        for name in ('sample','is_processed','lat'):
            if ('/'+name+'/c/0-axis-') in key.field and self.mode==name:
                # Decode using retained metadata's declared dtype.
                metadata=next(x for x in base.catalogue(source='wn3-native-460') if x['key']['field']=='zarr/predictions.zarr/zarr.json')
                from m4.cache import Key
                info=json.loads(base.get(Key(**metadata['key']))['payload'])['consolidated_metadata']['metadata']
                dtype=info['res_0p1/'+name]['data_type']
                values=np.frombuffer(Zstd().decode(rec['payload']),dtype=dtype).copy()
                if name=='sample':values[:2]=values[1::-1]
                elif name=='is_processed':values[init_index]=0
                else:values[1376]+=1
                rec['payload']=Zstd().encode(values.tobytes())
        return rec
for mode in ('missing','checksum','generation','sample','is_processed','lat'):
    try:extract_native(BadCache(mode))
    except ValueError:pass
    else:raise AssertionError(mode)
print('PASS genuine native records, independent Blosc2 and struct decoder, members, masks, mean summaries and corrupt input rejection')

# Native SQLite query compared against the independent three-hour explorer view.
run = r['initialization']
start = (datetime.fromisoformat(run) + timedelta(hours=r['leads'][0])).isoformat()
end = (datetime.fromisoformat(run) + timedelta(hours=r['leads'][-1])).isoformat()
# Explorer indices are legacy crop IDs. These are canonical native axis IDs.
sites = [252, 295]
cell_ids = [(1350 + y) * 3600 + 3060 + x for y, x in r['sites'].values()]
selection = dict(run=run, cell_ids=cell_ids, fields=tuple(r['arrays']), start=start, end=end)
with TrajectoryIndex(base) as index:
    revision = index.stage(**selection)
    result = index.query(**selection, revision=revision, cutoff=r['receipt'])
    early = (datetime.fromisoformat(r['receipt']) - timedelta(microseconds=1)).isoformat()
    before = index.query(**selection, revision=revision, cutoff=early)
assert result['members'] == r['members']
assert result['leads'] == r['leads']
assert result['receipt'] == r['receipt'] and result['expires'] == r['expires']
assert result['release'] is None and before['counts']['complete_members'] == 0
assert result['counts']['present'] == result['counts']['expected'] == 3072
assert result['counts']['complete_member_ids'] == r['members']
for m in r['members']:
    for t, _ in enumerate(r['leads']):
        for f, field in enumerate(result['fields']):
            for s, explorer_id in enumerate(sites):
                assert result['values'][m][t][f][s] == p['fields'][field][m][t][explorer_id]
                assert result['masks'][m][t][f][s] is False
print('PASS retained trajectory query, 3072 matching samples, 64 complete members, 0 before full receipt')
