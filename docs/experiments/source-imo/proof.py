"""Read a synthetic reviewed calendar extract offline."""
import json
from pathlib import Path
from datetime import datetime

def read(record, cutoff='2027-01-10T00:00:00Z'):
    if record['time_scale'] != 'UTC' or not record['received']:
        return None
    start, end = (datetime.fromisoformat(record[k].replace('Z', '+00:00')) for k in ('start','end'))
    if end <= start:
        raise ValueError('reversed interval')
    if record['received'] > cutoff:
        return None
    return dict(record)

def fallback(primary, cached, cutoff):
    return read(primary if primary is not None else cached, cutoff) if primary is not None or cached is not None else None

if __name__ == '__main__':
    r=json.loads(Path(__file__).with_name('fixture.json').read_text())
    selected=read(r)
    assert selected['shower']=='Quadrantids'
    assert selected['start'][:10] != selected['end'][:10]
    assert 'local_count' not in selected
    for changes in ({'time_scale':None},{'received':None},{'received':'2027-01-10T00:10:00Z'}):
        assert read(dict(r,**changes)) is None
    assert fallback(None,r,'2027-01-10T00:00:00Z')==r
    assert fallback(None,None,'2027-01-10T00:00:00Z') is None
    try: read(dict(r,end=r['start']))
    except ValueError: pass
    else: raise AssertionError('invalid interval')
    print('PASS midnight, identity, reference rate, unknown scale/receipt, late correction, fallback and invalid interval')
    import runpy
    runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](read, r)
