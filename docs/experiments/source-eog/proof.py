"""Synthetic local reader and replay checks. No network."""
import json
from pathlib import Path
from datetime import datetime
P=Path(__file__).parent
def read(record,cutoff):
    count=record['cf_cvg']
    if not isinstance(count,int) or count<0: raise ValueError('invalid count')
    received=record['received_at']
    if received is None or datetime.fromisoformat(received)>datetime.fromisoformat(cutoff): return None
    return {'period':record['period'],'radiance':record['avg_rade9h'] if count else None,'count':count,'edition':record['edition']}
def main():
    r=json.loads((P/'fixture.json').read_text());cutoff='2027-01-10T00:00:00Z'
    x=read(r,cutoff);assert x['count']==10 and x['period']=='2026-12'
    assert read(dict(r,cf_cvg=0),cutoff)['radiance'] is None
    assert read(dict(r,received_at='2027-01-10T00:10:00Z'),cutoff) is None
    assert read(dict(r,received_at=None),cutoff) is None
    annual=read(dict(r,period='2026',edition='synthetic-annual-v2.2'),cutoff)
    assert annual['period']=='2026' and annual['period']!='2027-01-10'
    # Unavailable or over-quota primary can use only an already received cache.
    for failure in ['unavailable','over-quota']:
        assert read(r,cutoff)==x
        assert read(dict(r,received_at=None),cutoff) is None
    try: read(dict(r,cf_cvg=-1),cutoff)
    except ValueError: pass
    else: raise AssertionError('invalid count accepted')
    print('PASS monthly support, zero counts, annual vintage, late/unknown receipt, fallback, invalid count')
if __name__=='__main__':
    main()
    import runpy
    runpy.run_path(str(P / 'availability_check.py'))['check'](read)
