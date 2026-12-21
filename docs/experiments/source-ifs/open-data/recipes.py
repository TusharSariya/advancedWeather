import json
def read_index(text):
    rows=[json.loads(x) for x in text.splitlines() if x.strip()]
    for r in rows:
        if type(r.get('_offset')) is not int or r['_offset']<0 or type(r.get('_length')) is not int or r['_length']<=0:
            raise ValueError('invalid byte range')
    return rows
def retrieve(allow_network=False):
    if not allow_network: raise RuntimeError('explicit opt-in required')
    from ecmwf.opendata import Client
    return Client(source='ecmwf',model='ifs',resol='0p25',maximum_retries=2).retrieve(date=20270109,time=18,stream='enfo',type='pf',number=7,step=6,param='msl',target='selected.grib2')
if __name__=='__main__': print('Offline default. Explicit opt-in required for retrieval.')
