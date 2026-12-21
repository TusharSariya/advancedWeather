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

def route(status, primary, cache, cutoff):
    from availability_check import select
    if status not in ('available', 'unavailable', 'over_quota'):
        raise ValueError('unknown route status')
    if status == 'available':
        selected = select(primary, cutoff, pixel)
        if selected:
            return 'primary', selected
    selected = select(cache, cutoff, pixel)
    return ('retained_context', selected) if selected else ('abstain', {})

if __name__ == '__main__':
    r=json.loads(Path(__file__).with_name('fixture.json').read_text())
    cutoff='2027-01-10T00:00:00Z'
    assert pixel(r,cutoff)=={'radiance':2.0,'units':'nW cm-2 sr-1','source_age_days':3}
    assert pixel(dict(r,raw=65535),cutoff) is None
    assert pixel(dict(r,received_at='2027-01-10T00:10:00Z'),cutoff) is None
    assert pixel(dict(r,received_at=None),cutoff) is None
    early = [dict(r, site=s, product='VNP46A2.002', qa=0, revision_number=1)
             for s in ('St Johns', 'Whitbourne')]
    assert route('available', early, [], cutoff) == ('primary', {r['site']: r for r in early})
    for status in ('unavailable', 'over_quota'):
        # A valid primary is deliberately ignored when its route fails.
        assert route(status, early, [], cutoff) == ('abstain', {})
        kind, selected = route(status, early, early, cutoff)
        assert kind == 'retained_context' and len(selected) == 2
        assert all(r['source_age_days'] == 3 for r in selected.values())
        for changes in ({'raw':65535}, {'qa':1}, {'source_age_days':8},
                        {'received_at':None}, {'received_at':'2027-01-10T00:10:00Z'},
                        {'product':'VJ146A2.002'}):
            assert route(status, early, [dict(r, **changes) for r in early], cutoff) == ('abstain', {})
        assert route(status, early, early[:1], cutoff) == ('abstain', {})
    print('PASS unavailable and over-quota primary, eligible cache and invalid-cache abstention')
    assert r['provider_publication'] is None
    print('PASS scaling, fill rejection, retained age, late/unknown receipt and unavailable-primary abstention')
    import runpy
    runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](pixel, r)
