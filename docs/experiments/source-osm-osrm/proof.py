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

    import csv
    from datetime import datetime, timedelta
    fields = 'source,route,product_version,access,disposition,purpose,reconsideration,checked_utc,evidence'.split(',')
    originals = list(csv.DictReader((P/'routes.csv').open()))
    recommendations = list(csv.DictReader((P/'dispositions.csv').open()))
    purposes = {'extract':'regional topology', 'osrm-local':'reproducible travel estimates',
                'overpass':'bounded road-tag context', 'osrm-demo':'hosted travel estimates',
                'commercial':'hosted travel estimates'}
    def validate(rows):
        def keys(items):
            return [tuple(x[k] for k in fields[:4]) for x in items]
        assert len(keys(rows)) == len(set(keys(rows)))
        assert set(keys(rows)) == set(keys(originals))
        for row in rows:
            assert set(row) == set(fields)
            assert all(isinstance(v,str) and v.strip() for v in row.values())
            assert row['disposition'] in {'Keep','Historical only','Fallback','Deferred','Rejected'}
            assert row['purpose'] == purposes[row['route']]
    validate(recommendations)
    validate(list(reversed(recommendations)))
    bad_tables = [recommendations[:-1], recommendations + [recommendations[0]]]
    for field, value in [('purpose','closure forecast'), ('disposition','Ready'), ('evidence',' '), ('access','wrong')]:
        changed = deepcopy(recommendations)
        next(x for x in changed if x['route']=='overpass')[field] = value
        bad_tables.append(changed)
    for table in bad_tables:
        try: validate(table)
        except AssertionError: pass
        else: raise AssertionError('invalid recommendation accepted')

    def replay(records, cutoff):
        clock = datetime.fromisoformat(cutoff.replace('Z','+00:00'))
        eligible=[]
        for record in records:
            receipt=record.get('received')
            if not receipt or record['graph']!='synthetic-A' or record['profile']!='driving': continue
            stamp=datetime.fromisoformat(receipt.replace('Z','+00:00'))
            if not timedelta(0)<=clock-stamp<=timedelta(days=1): continue
            if record['response']['sources']!=r['response']['sources']: continue
            if record['response']['destinations']!=r['response']['destinations']: continue
            eligible.append(record)
        return max(eligible,key=lambda x:x['received']) if eligible else None
    cutoff='2027-01-10T00:00:00Z'
    late=deepcopy(r)
    late['received']='2027-01-10T00:10:00Z'
    late['response']['durations'][0][1]=4800
    assert replay([r],cutoff)==r
    assert replay([r,late],cutoff)==r
    assert replay([r,late],late['received'])==late
    for field,value in [('received',None),('received',late['received']),('received','2027-01-08T23:55:00Z'),('graph','other'),('profile','walking')]:
        assert replay([dict(r,**{field:value})],cutoff) is None
    wrong=deepcopy(r)
    wrong['response']['sources'].reverse()
    assert replay([wrong],cutoff) is None
    print('PASS route recommendation integrity and edition-aware synthetic replay')
