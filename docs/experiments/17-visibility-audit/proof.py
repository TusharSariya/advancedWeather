"""Offline synthetic counting specification; no provider QC semantics implied."""
import csv
import json
from pathlib import Path
from datetime import datetime

HERE = Path(__file__).resolve().parent
START = '2026-11-01T00:00:00Z'
END = '2026-12-01T00:00:00Z'


def pages(first, retained):
    seen = set()
    rows = []
    while first:
        if first in seen or first not in retained:
            raise ValueError('pagination cycle or missing page')
        seen.add(first)
        page = retained[first]
        rows.extend(page['rows'])
        first = page['next']
    return rows


def count(rows):
    # Input adapter must normalize UTC, retain raw flags and validate station IDs.
    grouped = {}
    for row in rows:
        instant = datetime.fromisoformat(row['utc'].replace('Z', '+00:00'))
        if instant.utcoffset().total_seconds() != 0:
            raise ValueError('expected UTC')
        if START <= row['utc'] < END:
            grouped.setdefault((row['station'], row['utc']), []).append(row)
    nonempty = usable = conflicts = 0
    for versions in grouped.values():
        # No evidenced revision order: quarantine any distinct value/flag pair.
        pairs = {(str(r['value']), r['flag']) for r in versions}
        if len(pairs) != 1:
            conflicts += 1
            continue
        row = versions[0]
        value = row['value']
        if value is None or str(value).strip().upper() in ('', 'NA', 'ND'):
            continue
        nonempty += 1
        # Synthetic policy: blank flag only; zero is an actual numeric value.
        if row['flag'] == '' and isinstance(value, (int, float)) and value >= 0:
            usable += 1
    return dict(unique_hours=len(grouped), nonempty=nonempty,
                qc_usable=usable, conflicts=conflicts, possible_hours=720)


def main():
    if not __debug__:
        raise RuntimeError('run without optimization')
    fixture = json.loads((HERE / 'synthetic.json').read_text())
    rows = pages('p1', fixture['pages'])
    expected = dict(unique_hours=8, nonempty=4, qc_usable=2, conflicts=1, possible_hours=720)
    assert count(rows) == expected
    assert count(list(reversed(rows))) == expected
    assert count(rows + rows) == expected
    for bad in ({'p1': {'rows': [], 'next': 'p1'}},
                {'p1': {'rows': [], 'next': 'absent'}}):
        try:
            pages('p1', bad)
        except ValueError:
            pass
        else:
            raise AssertionError('incomplete pagination accepted')
    baseline = list(csv.DictReader((HERE / 'baseline-2026-12-21.csv').open()))
    assert len(baseline) == 13
    vis = {r['climate_id']: int(r['visibility']) for r in baseline}
    assert sum(vis.values()) == 1437 and vis['8403505'] == 719 and vis['8401703'] == 718
    assert sum(v > 0 for v in vis.values()) == 2
    comparison = list(csv.DictReader((HERE / 'comparison.csv').open()))
    assert len(comparison) == 13
    for b, c in zip(baseline, comparison):
        assert b['climate_id'] == c['climate_id']
        assert int(c['baseline_visibility']) == int(b['visibility'])
        assert int(c['missing_record_hours']) == 720 - int(b['utc_hours'])
        assert int(c['fresh_qc_usable']) == int(b['visibility'])
    from fetch import visibility_gaps, fetch
    from unittest.mock import patch, MagicMock
    gaps=visibility_gaps(rows)
    assert len(gaps['missing_observation_utc']) == 712
    assert len(gaps['present_but_unusable_visibility_utc']) == 6
    fresh=json.loads((HERE / 'fresh-derived.json').read_text())
    indexed={r['climate_id']:r for r in fresh}
    assert len(fresh)==len(indexed)==13
    assert set(indexed)==set(vis)
    for b,c in zip(baseline,comparison):
        actual=indexed[b['climate_id']]['counts']
        assert actual['nonempty']==int(c['fresh_nonempty'])==int(b['visibility'])
        assert actual['qc_usable']==int(c['fresh_qc_usable'])==int(b['visibility'])
        assert actual['unique_hours']==int(b['utc_hours'])
        assert actual['possible_hours']==720 and actual['conflicts']==0
    for record in fresh:
        assert record['received']['state']=='unknown'
        assert record['request_started']
        if record['climate_id'] in ('8403505','8401703'):
            assert record['visibility_gaps']['present_but_unusable_visibility_utc']==[]
            assert len(record['visibility_gaps']['all_unusable_visibility_utc'])==720-record['counts']['qc_usable']
    events=[]
    class Clock:
        @staticmethod
        def now(zone):
            events.append('clock')
            return datetime.fromisoformat('2026-12-21T00:00:00+00:00')
    response=MagicMock()
    def read(limit):
        events.append('read')
        return json.dumps(dict(features=[],links=[],numberReturned=0,numberMatched=0)).encode()
    response.__enter__.return_value.read.side_effect=read
    with patch('fetch.urllib.request.urlopen',return_value=response), patch('fetch.datetime',Clock):
        # Gap computation uses datetime construction, so preserve its tested real implementation.
        with patch('fetch.visibility_gaps',return_value={}):
            # fetch's missing-hour calculation also constructs datetime.
            Clock.__new__=staticmethod(lambda cls,*args: datetime(*args))
            fetched=fetch(dict(source_url='https://example.invalid',climate_id='synthetic'))
    assert events==['clock','read','clock']
    assert fetched['received']['state']=='known'
    print('PASS baseline=1437; synthetic=' + json.dumps(expected, sort_keys=True))


if __name__ == '__main__':
    main()
