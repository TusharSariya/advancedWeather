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
