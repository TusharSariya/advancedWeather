"""Synthetic necessary gates; not a native GHCNh adapter or complete #16 selector."""
import csv
import io
import json
from pathlib import Path
from datetime import datetime

if not __debug__:
    raise RuntimeError('Assertions must be enabled')
D = Path(__file__).parent
F = json.loads((D / 'fixture.json').read_text())

def select(rows, cutoff):
    result = {}
    for r in rows:
        if not r['received'] or datetime.fromisoformat(r['received']) > datetime.fromisoformat(cutoff):
            continue
        if r['verified'] != 'yes' or r['quality'] not in ('1', '5') or r['visibility'] == '999999':
            continue
        key = (r['site'], r['valid'], r['report'], int(r['visibility']), r['quality'])
        result.setdefault(key, []).append(r['reference'])
    return result

def route(primary, fallback, status, cutoff):
    return select(primary if status == 'ok' else fallback, cutoff)

rows = list(csv.DictReader(io.StringIO(F['psv']), delimiter='|'))
cutoff = F['cutoff']
a = select(rows[:2], cutoff)
assert len(a) == 1 and next(iter(a.values())) == ['ghcnh:A', 'isd:A']
assert next(iter(a))[3] == 10000
assert select(rows, cutoff) == a
assert len(select(rows, '2027-01-10T00:10:00+00:00')) == 2
for bad in rows[3:]:
    assert select([bad], cutoff) == {}
for status in ('unavailable', 'over-quota'):
    fallback = route(rows[:1], rows[1:2], status, cutoff)
    assert set(fallback) == set(a)
    assert route(rows[:1], [], status, cutoff) == {}
    assert route(rows[:1], rows[3:], status, cutoff) == {}
try:
    assert next(iter(a))[3] == 999
except AssertionError:
    pass
else:
    raise AssertionError('Negative case did not fail')
assert rows[3]['received'] == ''
print('PASS matched references; cutoff/equality; unknown; move; quality; fallback; negative case')

# Native file examples use a local reader, never a service request.
import runpy
reader = runpy.run_path(str(D / 'isd-file/recipes.py'))['read_record']
for case in json.loads((D / 'isd-file/examples.json').read_text()):
    if 'error' in case:
        try:
            reader(case['record'])
        except ValueError:
            pass
        else:
            raise AssertionError(case['name'])
    else:
        result = reader(case['record'])
        assert result['visibility_m'] == case['visibility_m']
        assert result['quality'] == case['quality']
        assert result['raw_record'] == case['record']
        assert result['censored'] == (case['name'] == 'capped')
print('PASS native ISD success, missing, cap, suspect, truncation and malformed digits')

ghcnh_reader = runpy.run_path(str(D / 'ghcnh-files/recipes.py'))['read_psv']
with (D / 'ghcnh-files/native-example.psv').open() as stream:
    parsed = ghcnh_reader(stream, expected_columns=5)
assert float(parsed[0]['visibility']) * 1000 == 10000
assert parsed[0]['visibility_Source_Code'] == '313'
try:
    ghcnh_reader(io.StringIO('STATION|DATE\na\n'), expected_columns=2)
except ValueError:
    pass
else:
    raise AssertionError('Truncated PSV accepted')
manifest = json.loads((D / 'ghcnh-files/examples.json').read_text())
assert len(manifest[0]['value'].strip().split('|')) == 329
assert ghcnh_reader(io.StringIO(manifest[0]['value'])) == []
print('PASS GHCNh visibility scaling, source metadata, width and incomplete row')

runpy.run_path(str(D / 'availability_check.py'))['check'](select, rows[0], cutoff)
