"""Offline research vectors, not an operational adapter."""
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

def select(rows, cutoff):
    candidates = [r for r in rows if r['received'] is not None
                  and r['received'] <= cutoff and r['revision'] is not None]
    return max(candidates, key=lambda r: r['revision']) if candidates else None

def route(primary_status, cache, cutoff):
    if primary_status == 'ok':
        return select(cache, cutoff), 'primary'
    if primary_status in ('unavailable', 'over_quota'):
        return select(cache, cutoff), 'cache_or_abstain'
    raise ValueError('unrecognized status')

def main():
    if not __debug__:
        raise RuntimeError('Run without -O')
    import importlib.util
    import io
    reader_spec = importlib.util.spec_from_file_location('bulk_reader', HERE / 'bulk-files/reader.py')
    reader = importlib.util.module_from_spec(reader_spec)
    reader_spec.loader.exec_module(reader)
    with (HERE / 'bulk-files/sample.csv').open() as stream:
        parsed = reader.read(stream)
    assert parsed[0][1] == 10 and parsed[1][1] is None
    try:
        reader.read(io.StringIO('wrong\nvalue\n'))
    except ValueError:
        pass
    else:
        raise AssertionError('missing headers accepted')
    samples = json.loads((HERE / 'geomet/examples.json').read_text())
    assert len(samples) == 4
    for sample in samples:
        assert sample['method'] == 'get' and sample['direction'] == 'response'
        if sample['status'] == '200':
            assert sample['value']['type'] == 'FeatureCollection'
    fixture = json.loads((HERE / 'fixture.json').read_text())
    audit = list(csv.DictReader((HERE / '../../research/station-audit.csv').resolve().open()))
    assert int(next(r for r in audit if r['climate_id'] == '8403505')['visibility']) == 719
    assert int(next(r for r in audit if r['climate_id'] == '8401000')['visibility']) == 0
    # Synthetic hourly keys demonstrate deduplication, not reconstruction of the audit.
    start = datetime(2026, 11, 1, tzinfo=timezone.utc)
    keys = [('8403505', (start + timedelta(hours=i)).isoformat()) for i in range(719)]
    assert len(set(keys + keys[:1])) == 719
    a, b, c = fixture['versions']
    assert select([a, b], fixture['decision'])['id'] == 'A'
    assert select([b, a, a], fixture['decision'])['id'] == 'A'
    assert select([a, b], b['received'])['id'] == 'B'
    assert select([c], fixture['decision']) is None
    assert c['received'] is None and c['visibility'] is None
    for status in ('unavailable', 'over_quota'):
        assert route(status, [a, b], fixture['decision'])[0]['id'] == 'A'
        assert route(status, [c], fixture['decision'])[0] is None
    try:
        route('malformed', [], fixture['decision'])
    except ValueError:
        pass
    else:
        raise AssertionError('failure case not rejected')
    rows = list(csv.DictReader((HERE / 'routes.csv').open()))
    assert len(rows) == 4 and all(None not in r for r in rows)
    assert all(r['source'] == 'eccc-hourly' for r in rows)
    import runpy
    runpy.run_path(str(HERE / 'availability_check.py'))['check'](select, fixture)
    print('PASS audit=719; duplicate adds 0; Cape Race unknown; late revision excluded; fallback/abstention; invalid status rejected; CSV=4')

if __name__ == '__main__':
    main()
