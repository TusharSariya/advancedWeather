"""Offline assertions: socket connections are forbidden throughout fixture/read tests."""
import json
import socket
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from reader import BASE, DIMS, Reader, fixture

sites = {'home': (47.56, -52.71), 'away': (47.42, -53.55)}
valid = [BASE, BASE+timedelta(hours=24), BASE+timedelta(hours=72)]
asof = BASE+timedelta(hours=10)
def read(r, **kw):
    return r.read(**(dict(sites=sites, as_of=asof, valid_hours=valid, byte_limit=1000000) | kw))
def reject(r, message, **kw):
    before = r.payload_reads
    try:
        read(r, **kw)
    except ValueError as e:
        assert message in str(e), str(e)
    else:
        raise AssertionError(message)
    assert r.payload_reads == before

with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')) as network:
    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        fixture(p/'a')
        fixture(p/'b', axes=tuple(reversed(DIMS)), reverse=True)
        a, b = Reader(p/'a'), Reader(p/'b')
        rows = read(a)
        assert rows == read(b)
        assert len(rows) == 1152
        assert {r['sample'] for r in rows} == set(range(64))
        assert all(r['run'] == BASE.isoformat() for r in rows)
        assert any(r['value'] == 0 and not r['missing'] for r in rows)
        assert any(r['valid'].startswith('2026-12-21') for r in rows)
        reject(a, 'budget', byte_limit=1)
        reject(a, 'budget', valid_hours=[BASE, BASE+timedelta(hours=1)], byte_limit=5000)
        reject(a, 'full-run', valid_hours=[BASE+timedelta(hours=i) for i in range(361)])
        reject(a, 'unavailable', as_of=BASE+timedelta(hours=1))
        reject(a, 'coverage', valid_hours=[BASE+timedelta(hours=400)])
        # Newer short run selected only when it supplies the whole window.
        short = read(a, valid_hours=[BASE+timedelta(hours=24)])
        assert short[0]['run'] == (BASE+timedelta(hours=6)).isoformat()
        future = read(a, as_of=BASE+timedelta(hours=15), valid_hours=[BASE+timedelta(hours=72)])
        assert future[0]['run'] == BASE.isoformat()  # unprocessed future slot excluded
        fixture(p/'missing', missing=True)
        reject(Reader(p/'missing'), 'missing member')
        fixture(p/'nan', nan=True)
        assert all(r['missing'] and r['value'] is None for r in read(Reader(p/'nan')))
        import zarr
        availability = zarr.open_group(str(p/'b'), mode='a')
        availability.attrs['available_hours'] = [None,8,14]
        reject(Reader(p/'b'), 'availability')
        availability.attrs['available_hours'] = [0,8,14]
        reject(Reader(p/'b'), 'availability')
        g = zarr.open_group(str(p/'missing'), mode='a')
        g.attrs['kind'] = 'percentiles'
        reject(Reader(p/'missing'), 'summaries')
        g = zarr.open_group(str(p/'a'), mode='a')
        g['total_cloud_cover'][0,0,0,1,1] = 1.1
        try:
            read(a)
        except ValueError as e:
            assert 'domain' in str(e)
        else:
            raise AssertionError('domain violation accepted')
        Path(__file__).with_name('example.json').write_text(json.dumps([r for r in rows if r['sample'] in (0,63)], indent=2)+'\n')
    assert network.call_count == 0
print('PASS: 1152 keyed rows; permuted axes/reversed latitude identical; readiness, missing, zero, domain, budget and full-run checks; zero network connections')
