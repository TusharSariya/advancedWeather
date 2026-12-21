"""Offline synthetic route exclusion; no retrieval or operational adapter."""
import json
from datetime import datetime
from pathlib import Path


def select(records, cutoff):
    eligible = [r for r in records if r['received'] is not None
                and datetime.fromisoformat(r['received']) <= cutoff]
    return max(eligible, key=lambda r: r['revision']) if eligible else None


def route(records, cutoff, arrival, direction='outbound', status='ok'):
    if status != 'ok':
        return 'unknown'
    r = select(records, cutoff)
    if (r and r['segment'] == 'illustrative-outbound'
            and r['direction'] == direction and r['closure'] is True
            and datetime.fromisoformat(r['start']) <= arrival
            < datetime.fromisoformat(r['end'])):
        return 'removed'
    return 'unknown'


def main():
    records = json.loads(Path(__file__).with_name('fixture.json').read_text())['versions']
    cutoff = datetime.fromisoformat('2027-01-10T00:00:00+00:00')
    arrival = datetime.fromisoformat('2027-01-10T02:00:00+00:00')
    cases = [
        (route(records, cutoff, arrival), 'removed'),
        (route(records, cutoff, arrival, 'reverse'), 'unknown'),
        (route([], cutoff, arrival), 'unknown'),
        (route([dict(records[0], end='2027-01-10T02:00:00+00:00')], cutoff, arrival), 'unknown'),
        (select(records, cutoff)['id'], 'A'),
        (select(records, datetime.fromisoformat('2027-01-10T00:10:00+00:00'))['id'], 'B'),
        (route([dict(records[0], received=None)], cutoff, arrival), 'unknown'),
        (route(records, cutoff, arrival, status='unavailable'), 'unknown'),
        (route(records, cutoff, arrival, status='over-quota'), 'unknown'),
        (records[0]['published'], None),
    ]
    for actual, expected in cases:
        if actual != expected:
            raise AssertionError((actual, expected))
    print('PASS: 10 synthetic checks; no live validation')


if __name__ == '__main__':
    main()
