"""Offline issue-18 comparison; standard library only, no requests."""
import csv
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
EXPECTED = {
    'stjohns': [(79.3, 9.0), (95.8, 24.1), (108.1, 34.1), (131.4, 47.3)],
    'whitbourne': [(78.7, 8.4), (95.1, 23.6), (107.3, 33.6), (130.3, 46.9)],
}
TIMES = ['00:00', '01:30', '02:30', '04:00']
CONVENTION = 'deg;true-north-clockwise;topocentric;AIRLESS;UTC'


def delta(a, b):
    return (a - b + 180) % 360 - 180


def parse(response):
    text = response.get('result', '')
    if response.get('error') or '$$SOE' not in text or '$$EOE' not in text:
        raise ValueError('missing ephemeris rows or provider error')
    rows = {}
    for fields in csv.reader(io.StringIO(text.split('$$SOE')[1].split('$$EOE')[0])):
        if not fields:
            continue
        t = datetime.strptime(fields[0].strip(), '%Y-%b-%d %H:%M').replace(tzinfo=timezone.utc)
        values = tuple(map(float, fields[3:5]))
        if len(values) != 2 or not all(map(math.isfinite, values)):
            raise ValueError('invalid angles')
        if t in rows:
            raise ValueError('duplicate UTC')
        rows[t] = values
    if not rows:
        raise ValueError('missing ephemeris rows')
    return rows


def load(site):
    return parse(json.loads((ROOT / (site + '.json')).read_text())['response'])


def residuals(site, rows):
    result = []
    for time, expected in zip(TIMES, EXPECTED[site]):
        key = datetime.fromisoformat('2027-01-10T' + time + ':00+00:00')
        actual = rows[key]
        for i, name in enumerate(['azimuth', 'elevation']):
            error = delta(actual[i], expected[i]) if i == 0 else actual[i] - expected[i]
            result.append([site, key.isoformat(), name, expected[i], actual[i], round(error, 9)])
    return result


def main():
    tracks = {site: load(site) for site in EXPECTED}
    assert set(tracks['stjohns']) == set(tracks['whitbourne'])
    assert len(tracks['stjohns']) == 11
    for rows in tracks.values():
        assert all((b-a).total_seconds() == 1800 for a,b in zip(list(rows),list(rows)[1:]))
    local = datetime(2027, 1, 9, 20, 30, tzinfo=ZoneInfo('America/St_Johns'))
    assert local.astimezone(timezone.utc).isoformat() == '2027-01-10T00:00:00+00:00'
    assert datetime(2027,1,10,3,30,tzinfo=timezone.utc).astimezone(ZoneInfo('America/St_Johns')).isoformat() == '2027-01-10T00:00:00-03:30'
    assert (359 + 0.5 * delta(1, 359)) % 360 == 0
    values = [r for s, rows in tracks.items() for r in residuals(s, rows)]
    maximum = max(abs(r[-1]) for r in values)
    assert maximum <= .050000001
    reversed_error = max(abs(r[-1]) for r in residuals('stjohns', load('reversed')))
    assert reversed_error > .050000001
    for bad in [{}, {'result':'successful envelope'}, {'result':'$$SOE\n$$EOE'}, {'error':'bad input'}]:
        try:
            parse(bad)
        except ValueError:
            pass
        else:
            raise AssertionError('accepted missing rows')
    expected_csv = [['site','utc','angle','expected_deg','actual_deg','residual_deg']] + values
    with (ROOT / 'residuals.csv').open() as f:
        assert list(csv.reader(f)) == [[str(v) for v in row] for row in expected_csv]
    output = [['site','utc','azimuth_deg','elevation_deg','convention']]
    output += [[site,t.isoformat(),*angles,CONVENTION] for site,rows in tracks.items() for t,angles in rows.items()]
    with (ROOT / 'tracks.csv').open() as f:
        assert list(csv.reader(f)) == [[str(v) for v in row] for row in output]
    print(f'PASS: 16 angles; max error {maximum:.9f} deg; 22 keyed rows')
    print(f'PASS: reversed longitude rejected; max error {reversed_error:.9f} deg')
    print('PASS: UTC equality, local midnight, north wrap, four missing/error cases, both CSVs')


if __name__ == '__main__':
    main()
