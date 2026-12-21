"""Offline synthetic contract fragment; no GRIB or remote operations."""
import json
from pathlib import Path
from datetime import datetime


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def usable(record, cutoff):
    if not record['complete'] or record['kind'] != 'numeric' or record['fill']:
        return False
    if record['received'] is None:
        return False
    return stamp(record['issued']) <= stamp(record['received']) <= stamp(cutoff)


def choose(records, cutoff):
    eligible = [r for r in records if usable(r, cutoff)]
    return max(eligible, key=lambda r: r['revision']) if eligible else None


def normalize(record):
    if record['units'] not in ('km', 'm'):
        raise ValueError('unknown units')
    return {**record, 'value': record['value'] * (1000 if record['units'] == 'km' else 1), 'units': 'm'}


def fallback(status, primary, cache, cutoff):
    return choose(primary if status == 'ok' else cache, cutoff)


def check(condition):
    if not condition:
        raise RuntimeError('synthetic check failed')


a = json.loads(Path(__file__).with_name('fixture.json').read_text())
b = {**a, 'id': 'B', 'revision': 2, 'received': '2027-01-10T00:10:00Z', 'value': 1}
cutoff = '2027-01-10T00:00:00Z'
n = normalize(a)
check(n['value'] == 2000 and n['units'] == 'm')
check((n['cell'], n['valid']) == (a['cell'], a['valid']))
check(choose([a,b], cutoff)['id'] == 'A')
check(choose([a,b], b['received'])['id'] == 'B')
check(a['published'] is None and usable(a, cutoff))
check(choose([{**a, 'received': None}], cutoff) is None)
for change in ({'complete': False}, {'fill': True}, {'kind': 'map'}):
    check(choose([{**a, **change}], cutoff) is None)
for status in ('unavailable', 'over_quota'):
    check(normalize(fallback(status, [b], [a], cutoff))['value'] == 2000)
check(fallback('unavailable', [a], [{**a, 'kind': 'map'}], cutoff) is None)
print('PASS: 12 synthetic checks')

# Native examples are sidecars, not HTTP weather JSON.
import importlib.util
import tempfile
root = Path(__file__).parent
spec = importlib.util.spec_from_file_location('local_reader', root / 'local/reader.py')
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)
wire = b'GRIB' + bytes([0, 0, 0, 2]) + (20).to_bytes(8, 'big') + b'7777'
check(reader.envelope(wire) == wire)
try:
    reader.envelope(wire[:-1])
except ValueError:
    pass
else:
    raise RuntimeError('partial native message accepted')
obj = reader.sidecar(root / 'local/sample.json')
check(obj['values'] == [2000, None])
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'bad.json'
    path.write_text(json.dumps({**obj, 'Ni': 3}))
    try:
        reader.sidecar(path)
    except ValueError:
        pass
    else:
        raise RuntimeError('bad cell count accepted')
api = json.loads((root / 'datamart/openapi.json').read_text())
examples = json.loads((root / 'datamart/examples.json').read_text())
op = next(iter(api['paths'].values()))['get']
check(examples[0]['operationId'] == op['operationId'])
check(examples[0]['method'] == 'get' and examples[0]['status'] == '200')
print('PASS: native envelope, decoded sidecar, negative cases and operation binding')

import runpy
runpy.run_path(str(root / 'availability_check.py'))['check'](choose, a)
