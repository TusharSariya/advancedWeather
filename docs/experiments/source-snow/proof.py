"""Offline synthetic cell extraction and availability checks."""
import json
from pathlib import Path
P = Path(__file__).parent

def read_cell(record, cutoff='2027-01-10T00:00:00Z', available=True):
    value = record['Day_CMG_Snow_Cover']
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError('invalid uint8')
    if not available or not record['received'] or record['received'] > cutoff or record['gap_filled']:
        return None
    if value > 100 or record['Snow_Spatial_QA'] > 1:
        return None
    return {'fraction': value / 100, 'acquired': record['acquired']}

if __name__ == '__main__':
    r = json.loads((P/'fixture.json').read_text())
    assert read_cell(r) == {'fraction':0.4,'acquired':'2027-01-09'}
    for changes in ({'Day_CMG_Snow_Cover':250},{'gap_filled':True},{'received':None},{'received':'2027-01-10T00:10:00Z'}):
        assert read_cell(dict(r, **changes)) is None
    assert read_cell(r, available=False) is None
    try: read_cell(dict(r, Day_CMG_Snow_Cover=-1))
    except ValueError: pass
    else: raise AssertionError('invalid uint8 accepted')
    print('PASS 40 percent, cloud, stale fill, unknown receipt, late receipt, outage and invalid code')
    import runpy
    runpy.run_path(str(P/'availability_check.py'))['check'](read_cell, r)
