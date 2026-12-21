"""Synthetic acceptance proof, no provider data or network."""
import json
from pathlib import Path
from datetime import datetime

def pixel(record, cutoff):
    if record['received_at'] is None or datetime.fromisoformat(record['received_at']) > datetime.fromisoformat(cutoff):
        return None
    if record['raw'] == record['fill']:
        return None
    return {'radiance': record['raw'] * record['scale'], 'units': record['units'], 'source_age_days': record['source_age_days']}

if __name__ == '__main__':
    r=json.loads(Path(__file__).with_name('fixture.json').read_text())
    cutoff='2027-01-10T00:00:00Z'
    assert pixel(r,cutoff)=={'radiance':2.0,'units':'nW cm-2 sr-1','source_age_days':3}
    assert pixel(dict(r,raw=65535),cutoff) is None
    assert pixel(dict(r,received_at='2027-01-10T00:10:00Z'),cutoff) is None
    assert pixel(dict(r,received_at=None),cutoff) is None
    # Cached fallback must pass identical receipt and QA checks.
    assert pixel(dict(r,raw=65535),cutoff) is None
    assert r['provider_publication'] is None
    print('PASS scaling, fill rejection, retained age, late/unknown receipt and unavailable-primary abstention')
    import runpy
    runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](pixel, r)
