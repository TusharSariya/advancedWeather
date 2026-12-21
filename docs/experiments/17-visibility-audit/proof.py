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
    print('PASS baseline=1437; synthetic=' + json.dumps(expected, sort_keys=True))


if __name__ == '__main__':
    main()
