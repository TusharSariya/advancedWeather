"""Offline simulated native-shape comparison; standard library only."""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def normalize(payload):
    if payload['kind'] != 'summary' or 'member' in payload:
        raise ValueError('summary/member boundary')
    if payload['run'] != '2027-01-09T12:00:00Z':
        raise ValueError('wrong run')
    if not payload.get('received') or payload['received'] > '2027-01-10T00:00:00Z':
        raise ValueError('unknown or late receipt')
    native = payload['native']
    if payload['route'] == 'bigquery':
        if not native['jobComplete'] or native.get('pageToken'):
            raise ValueError('unfinished result')
        names = [f['name'] for f in native['schema']['fields']]
        rows = [dict(zip(names, [v['v'] for v in r['f']])) for r in native['rows']]
    elif payload['route'] == 'earth-engine':
        rows = [f['properties'] for f in native['result']['features']]
    else:
        rows = native['decoded_selection']
    expected = {(site, hour) for site in ['st-johns', 'whitbourne'] for hour in [12,13,14]}
    result = {}
    for row in rows:
        site, hour = row['site'], int(row['hour'])
        cell = {'st-johns': [47.6,-52.7], 'whitbourne': [47.4,-53.6]}[site]
        if [float(row['lat']),float(row['lon'])] != cell:
            raise ValueError('wrong cell')
        if row['valid'] != f'2027-01-10T0{hour-12}:00:00Z':
            raise ValueError('wrong valid time')
        for stat in ['mean','p50']:
            key = (site,hour,stat)
            if key in result:
                raise ValueError('duplicate')
            value = row[stat]
            # Provider fraction -> display percentage. Null is never zero.
            result[key] = None if value is None else round(float(value)*100,8)
    if {(s,h) for s,h,_ in result} != expected:
        raise ValueError('partial result')
    return result


def main():
    fixtures = json.loads((ROOT/'fixture.json').read_text())
    baseline = normalize(fixtures[0])
    assert all(normalize(p) == baseline for p in fixtures)
    assert len(baseline) == 12 and baseline['st-johns',12,'mean'] == 0
    assert baseline['whitbourne',14,'mean'] is None
    mutations = [lambda p: p.update(run='2027-01-09T18:00:00Z'),
                 lambda p: p.update(received='2027-01-10T00:01:00Z'),
                 lambda p: p.update(received=None),
                 lambda p: p.update(member=7),
                 lambda p: p['native']['decoded_selection'][0].update(lat=48),
                 lambda p: p['native']['decoded_selection'].pop(),
                 lambda p: p['native']['decoded_selection'][0].update(valid='2027-01-11T00:00:00Z')]
    for mutate in mutations:
        bad = copy.deepcopy(fixtures[0]); mutate(bad)
        try:
            normalize(bad)
        except ValueError:
            continue
        raise AssertionError('negative case accepted')
    bad = copy.deepcopy(fixtures[1]); bad['native']['pageToken'] = 'more'
    try:
        normalize(bad)
    except ValueError:
        pass
    else:
        raise AssertionError('partial page accepted')
    print('PASS: three routes, six keys per statistic, zero/null preserved, eight negative cases')

if __name__ == '__main__':
    main()
