"""Synthetic native matrix and receipt checks, offline."""
import json
from pathlib import Path
P=Path(__file__).parent
def minutes(record, origin=0, destination=1, available=True):
    if not available or not record.get('received') or record['received']>'2027-01-10T00:00:00Z': return None
    response=record['response']
    if response.get('code')!='Ok': return None
    rows=response['durations']
    if len(rows)!=len(response['sources']) or any(len(r)!=len(response['destinations']) for r in rows): raise ValueError('matrix dimensions')
    value=rows[origin][destination]
    if value is None:return None
    if type(value) not in (int,float) or value<0: raise ValueError('duration')
    return value/60
if __name__=='__main__':
    r=json.loads((P/'fixture.json').read_text())
    assert minutes(r)==75
    assert minutes(r,1,0) is None
    assert minutes(dict(r,received=None)) is None
    assert minutes(dict(r,received='2027-01-10T00:10:00Z')) is None
    assert minutes(r,available=False) is None
    bad=dict(r,response=dict(r['response'],durations=[[0]]))
    try: minutes(bad)
    except ValueError:pass
    else:raise AssertionError('bad matrix accepted')
    print('PASS conversion, order, null, unknown and late receipt, outage and malformed matrix')

    from copy import deepcopy
    route=json.loads((P/'osrm/examples.json').read_text())[0]['value']['routes'][0]
    def check_route(value):
        for leg in value['legs']:
            for step in leg['steps']:
                assert type(step['duration']) in (int,float) and step['duration']>=0
                geometry=step['geometry']
                assert geometry['type']=='LineString' and len(geometry['coordinates'])>=2
                assert all(len(c)==2 and all(type(v) in (int,float) for v in c) for c in geometry['coordinates'])
    check_route(route)
    for field,value in [('duration','4500'),('geometry',{'type':'LineString','coordinates':[[1]]})]:
        malformed=deepcopy(route)
        malformed['legs'][0]['steps'][0][field]=value
        try:check_route(malformed)
        except AssertionError:pass
        else:raise AssertionError('malformed nested step accepted')
    print('PASS nested route geometry and step failures')
