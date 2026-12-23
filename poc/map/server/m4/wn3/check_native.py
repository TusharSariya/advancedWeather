"""Private retained data comparison. Output contains no forecast values."""
import argparse
import copy
import json
import math
import socket
import sqlite3
import struct
import tempfile
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from hashlib import file_digest, sha256
from pathlib import Path
from unittest.mock import patch

import blosc2
import numpy as np

from . import FIELDS, SITES, summary
from .expanded import (
    ALIASES, DEFAULT_DB, SOURCE, ExpandedIndex, _Archive, _encode, _private, _read, _sha, _utc,
)
from .native import (
    BLOSC, BYTE_CODEC, EPOCH, INDEX_CODECS, INNER, OUTER, P, R,
    NativeReader, campaign_cache, extract_native, projection,
)
from .trajectories import TrajectoryIndex


def check_original():
    base = campaign_cache()
    r = extract_native(base)
    p = projection(r)
    for field,a in r['arrays'].items():
        second=blosc2.decompress(r['compressed'][field])
        values=np.array([v[0] for v in struct.iter_unpack('<f',second)]).reshape(64,3,45,45)
        assert np.array_equal(a,values,equal_nan=True)
        for site,(y,x) in r['sites'].items():
            assert np.isfinite(a[:,:,y,x]).all()
        for site,cell_index in [('st-johns',252),('whitbourne',295)]:
            y,x=r['sites'][site]
            for member in range(64):
                for hour in range(3):
                    assert p['fields'][field][member][hour][cell_index]==float(a[member,hour,y,x])
        for hour,lead in enumerate(r['leads']):
            valid=(datetime.fromisoformat(r['initialization']) + timedelta(hours=lead)).isoformat()
            with patch.object(summary, 'campaign_cache', return_value=base):
                mean_view = summary.view(valid, field, 'mean')
            assert mean_view['status']=='available'
            for cell in mean_view['cells']:
                i=cell['index']
                native=[p['fields'][field][member][hour][i] for member in range(64)]
                if None in native or cell['value'] is None:continue
                mean=float(np.mean(np.array(native,dtype=np.float32)))
                if field.endswith('cloud_cover'):mean*=100
                assert np.isclose(mean,cell['value'],rtol=2e-5,atol=2e-5),'summary disagreement'
    assert all(p['fields'][f][0][0][0] is None for f in p['fields'])
    init_index = NativeReader(r['initialization'], base).init_index
    class BadCache:
        def __init__(self,mode):self.mode=mode
        def catalogue(self,**kwargs):
            rows=base.catalogue(**kwargs)
            if self.mode=='missing':rows=[x for x in rows if 'total_cloud_cover/' not in x['key']['field']]
            return rows
        def get(self,key):
            rec=copy.deepcopy(base.get(key))
            if key.field.endswith('-suffix') and self.mode=='checksum':
                rec['payload']=rec['payload'][:-1]+bytes([rec['payload'][-1]^1])
            if '-inner-' in key.field and self.mode=='generation':rec['key']['revision']='wrong'
            from numcodecs import Zstd
            for name in ('sample','is_processed','lat'):
                if ('/'+name+'/c/0-axis-') in key.field and self.mode==name:
                    # Decode using retained metadata's declared dtype.
                    metadata=next(x for x in base.catalogue(source='wn3-native-460') if x['key']['field']=='zarr/predictions.zarr/zarr.json')
                    from m4.cache import Key
                    info=json.loads(base.get(Key(**metadata['key']))['payload'])['consolidated_metadata']['metadata']
                    dtype=info['res_0p1/'+name]['data_type']
                    values=np.frombuffer(Zstd().decode(rec['payload']),dtype=dtype).copy()
                    if name=='sample':values[:2]=values[1::-1]
                    elif name=='is_processed':values[init_index]=0
                    else:values[1376]+=1
                    rec['payload']=Zstd().encode(values.tobytes())
            return rec
    for mode in ('missing','checksum','generation','sample','is_processed','lat'):
        try:extract_native(BadCache(mode))
        except ValueError:pass
        else:raise AssertionError(mode)
    print('PASS genuine native records, independent Blosc2 and struct decoder, members, masks, mean summaries and corrupt input rejection')

    # Native SQLite query compared against the independent three-hour explorer view.
    run = r['initialization']
    start = (datetime.fromisoformat(run) + timedelta(hours=r['leads'][0])).isoformat()
    end = (datetime.fromisoformat(run) + timedelta(hours=r['leads'][-1])).isoformat()
    # Explorer indices are legacy crop IDs. These are canonical native axis IDs.
    sites = [252, 295]
    cell_ids = [(1350 + y) * 3600 + 3060 + x for y, x in r['sites'].values()]
    selection = dict(run=run, cell_ids=cell_ids, fields=tuple(r['arrays']), start=start, end=end)
    with TrajectoryIndex(base) as index:
        revision = index.stage(**selection)
        result = index.query(**selection, revision=revision, cutoff=r['receipt'])
        early = (datetime.fromisoformat(r['receipt']) - timedelta(microseconds=1)).isoformat()
        before = index.query(**selection, revision=revision, cutoff=early)
        outside = (datetime.fromisoformat(start) - timedelta(hours=1)).isoformat()
        unavailable = index.query(**(selection | {'start': outside, 'end': outside}),
                                  revision=revision, cutoff=r['receipt'])
    assert result['members'] == r['members']
    assert result['leads'] == r['leads']
    assert result['receipt'] == r['receipt'] and result['expires'] == r['expires']
    assert result['release'] is None and before['counts']['complete_members'] == 0
    assert result['counts']['present'] == result['counts']['expected'] == 3072
    assert result['counts']['complete_member_ids'] == r['members']
    for m in r['members']:
        for t, _ in enumerate(r['leads']):
            for f, field in enumerate(result['fields']):
                for s, explorer_id in enumerate(sites):
                    assert result['values'][m][t][f][s] == p['fields'][field][m][t][explorer_id]
                    assert result['masks'][m][t][f][s] is False
    assert unavailable['counts']['expected'] == 1024 and unavailable['counts']['present'] == 0
    print('PASS retained trajectory query, 3072 matching samples, 64 complete members, '
          f'{before["counts"]["present"]} eligible samples and 0 complete paths before full receipt')


def independent_axes(archive, run):
    import zstandard

    root = json.loads(archive.media(P + 'zarr.json'))
    meta = root['consolidated_metadata']['metadata']
    assert root['zarr_format'] == 3
    run_index = (run - EPOCH) // timedelta(hours=1)
    assert EPOCH + timedelta(hours=run_index) == run and run.hour % 6 == 0
    axes = {}
    axis_specs = {
        'init_time': ('q', 'hours since 2024-01-01 00:00:00'),
        'sample': ('i', '1'),
        'lead_time': ('q', 'hours'),
        'lat': ('f', 'degrees_north'),
        'lon': ('f', 'degrees_east'),
        'is_processed': ('b', None),
        'max_lead_hours': ('f', 'hours'),
    }
    for name, (fmt, units) in axis_specs.items():
        item = meta['res_0p1/' + name]
        assert item['attributes'].get('units') == units, 'native axis units'
        assert [codec['name'] for codec in item['codecs']] == ['bytes', 'zstd']
        chunk_size, = item['chunk_grid']['configuration']['chunk_shape']
        indexed = name in ('init_time', 'is_processed', 'max_lead_hours')
        chunk_number, offset = divmod(run_index, chunk_size) if indexed else (0, 0)
        encoded = archive.media(f'{R}{name}/c/{chunk_number}')
        raw = zstandard.ZstdDecompressor().decompress(
            encoded, max_output_size=chunk_size * struct.calcsize(fmt))
        axis = struct.unpack(f'<{chunk_size}{fmt}', raw)
        axes[name] = axis[offset] if indexed else axis
    assert axes['init_time'] == run_index and axes['is_processed'] == 1
    assert axes['max_lead_hours'] == 360 and axes['lead_time'] == tuple(range(1, 361))
    assert axes['sample'] == tuple(range(64))
    assert len(axes['lat']) == 1801 and len(axes['lon']) == 3600
    assert all(abs(value - (i / 10 - 90)) < 1e-5 for i, value in enumerate(axes['lat']))
    assert all(abs(value - i / 10) < 2e-5 for i, value in enumerate(axes['lon']))

    # Use the exact decimal grid to resolve nearest-cell ties, then read the
    # actual float32 centers from the independent coordinate decoder.
    centers = [(min(range(1801), key=lambda i: (abs(i - round((lat + 90) * 10, 5)), i)),
                min(range(3600), key=lambda i: (abs(i - round(lon * 10, 5)), i)))
               for lat, lon in SITES]
    cells = [dict(id=row * 3600 + col, alias=alias, lat=axes['lat'][row], lon=axes['lon'][col])
             for (row, col), alias in zip(centers, ALIASES)]
    return run_index, centers, cells, meta


def independent_chunk(payload, centers):
    # Blosc2 decodes the native Blosc1 frame. Struct addresses each float
    # directly so the reference never uses NumCodecs' array or NumPy reshape.
    size = math.prod(INNER) * 4
    assert 16 <= len(payload) <= size + 16
    assert struct.unpack_from('<I', payload, 4)[0] == size
    assert struct.unpack_from('<I', payload, 12)[0] == len(payload)
    raw = blosc2.decompress(payload)
    assert len(raw) == size
    return [[[struct.unpack_from('<f', raw, ((member * 3 + hour) * 45**2
               + (row % 45) * 45 + col % 45) * 4)[0] for row, col in centers]
             for hour in range(3)] for member in range(64)]


def independent_reference(archive_dir, bands_dir):
    import google_crc32c

    bands_dir = _private(bands_dir, directory=True)
    first = json.loads(_read(bands_dir / 'band-00.json', 2_097_152))
    run, expires = (_utc(first[k]) for k in ('initialization', 'expires'))
    now = time.time()
    assert now < expires.timestamp() <= now + 604800, 'archive expired or retention exceeds seven days'
    archive = _Archive(_private(archive_dir, directory=True), expires.timestamp(), now)
    sentinel = archive.descriptor(f'zarr/sentinels/{run:%Y-%m-%dT%H}/res_0p1/success')
    readiness = _utc(sentinel['timeCreated'])
    assert sentinel['size'] == '0' and run <= readiness
    run_index, centers, cells, meta = independent_axes(archive, run)
    controls = archive.reads.copy()
    assert readiness.timestamp() <= min(receipt for _, receipt in controls.values())
    units = {}
    for field in FIELDS:
        item = meta['res_0p1/' + field]
        assert item['dimension_names'] == ['init_time', 'sample', 'lead_time', 'lat', 'lon']
        assert item['data_type'] == 'float32' and item['fill_value'] == 'NaN'
        assert item['chunk_grid']['configuration']['chunk_shape'] == list(OUTER)
        assert item['codecs'] == [dict(name='sharding_indexed', configuration=dict(
            chunk_shape=list(INNER), index_location='end', codecs=[BYTE_CODEC, BLOSC],
            index_codecs=INDEX_CODECS))]
        unit = item['attributes']['units']
        assert unit in ({'1'} if field.endswith('cloud_cover') else {'K'} if 'temperature' in field
                        else {'m/s', 'm s-1', 'm s**-1'})
        units[field] = unit

    expected = np.empty((64, 360, len(FIELDS), len(cells)), dtype=np.float32)
    receipts = []
    row, col = centers[0]
    index_size = 8 * 9 * 8 * 16 + 4
    for block in range(15):
        doc = json.loads(_read(bands_dir / f'band-{block:02}.json', 2_097_152))
        start = block * 24
        leads = range(start + 1, start + 25)
        assert doc['leads'] == list(leads)
        assert doc['valid'] == [(run + timedelta(hours=lead)).isoformat() for lead in leads]
        assert doc['initialization'] == run.isoformat() and doc['release'] is None
        assert _utc(doc['readiness']) == readiness and _utc(doc['expires']) == expires
        assert doc['members'] == list(range(64)) and doc['town_aliases'] == list(ALIASES)
        assert doc['centers'] == [[cell['lat'], cell['lon']] for cell in cells]
        assert doc['units'] == units and doc['source'] == SOURCE
        assert doc['control_digests'] == {key: digest for key, (digest, _) in controls.items()}
        archive.reads = controls.copy()
        for f, field in enumerate(FIELDS):
            parent = doc['parents'][field]
            name = f'{R}{field}/c/{run_index}/0/{block}/{row // 405}/{col // 360}'
            descriptor = archive.descriptor(name)
            total, generation = int(descriptor['size']), descriptor['generation']
            assert (name, total, generation) == (parent['object'], parent['size'], parent['generation'])
            index_start = total - index_size
            assert index_start > 0
            suffix = archive.interval(name, generation, total, (index_start, total - 1))
            assert sha256(suffix).hexdigest() == parent['index_digest']
            assert google_crc32c.value(suffix[:-4]) == struct.unpack_from('<I', suffix, index_size - 4)[0]
            spans = []
            assert len(parent['payload_digests']) == 8
            for step, digest in enumerate(parent['payload_digests']):
                index = step * 9 * 8 + (row % 405 // 45) * 8 + col % 360 // 45
                offset, length = struct.unpack_from('<QQ', suffix, index * 16)
                end = offset + length - 1
                assert 0 <= offset <= end < index_start and length <= math.prod(INNER) * 4 + 16
                spans.append([offset, end])
                payload = archive.interval(name, generation, total, (offset, end))
                assert sha256(payload).hexdigest() == digest
                t = start + step * 3
                expected[:, t:t+3, f, :] = independent_chunk(payload, centers)
            assert spans == parent['ranges']
            reported = np.where(np.isnan(expected[:, start:start+24, f, :]),
                                None, expected[:, start:start+24, f, :])
            assert reported.tolist() == doc['values'][field], 'band disagrees with independent decoder'
        receipt = _utc(doc['receipt'])
        assert receipt == datetime.fromtimestamp(max(when for _, when in archive.reads.values()), timezone.utc)
        assert readiness <= receipt < expires
        receipts.append(receipt)
    return dict(run=run, expires=expires, units=units, cells=cells, readiness=readiness,
                receipts=receipts, expected=expected)


def compare_sqlite(index, reference):
    run = reference['run']
    snapshot, = [row for row in index.snapshots()
                 if row['run'] == run.isoformat() and row['available_leads'] == list(range(1, 361))]
    start = (run + timedelta(hours=1)).isoformat()
    end = (run + timedelta(hours=360)).isoformat()
    cutoff = max(reference['receipts']).isoformat()
    selection = dict(run=run.isoformat(), revision=snapshot['revision'], cutoff=cutoff,
                     fields=FIELDS, cell_ids=[cell['id'] for cell in reference['cells']], start=start, end=end)
    result = index.query(**selection)
    valid = [(run + timedelta(hours=hour)).isoformat() for hour in range(1, 361)]
    assert result['valid'] == valid and result['leads'] == list(range(1, 361))
    assert result['fields'] == list(FIELDS) and result['members'] == list(range(64))
    assert result['cells'] == reference['cells'] and result['units'] == reference['units']
    assert result['release'] is None and result['readiness'] == reference['readiness'].isoformat()
    assert result['expires'] == reference['expires'].isoformat() and result['receipt'] == cutoff
    raw = reference['expected']
    # Compare losslessly at the public Python float boundary. Never print values.
    assert np.array_equal(np.asarray(result['values'], dtype=float), raw, equal_nan=True)
    assert np.array_equal(result['masks'], np.isnan(raw))
    assert result['counts']['present'] == result['counts']['expected'] == 368_640
    assert result['counts']['complete_member_ids'] == list(range(64))
    return selection, result, valid


def check_repair(database, selection):
    middle, field = 180, FIELDS[0]
    receipt = _utc(selection['cutoff'])
    later = (receipt + timedelta(microseconds=1)).isoformat()
    with tempfile.TemporaryDirectory(prefix='wn3-repair-') as directory:
        copied = Path(directory).resolve() / 'copy.sqlite'
        copied.touch(mode=0o600)
        with ExpandedIndex(database) as source, closing(sqlite3.connect(copied)) as db, db:
            source.db.backup(db)
            band, original = db.execute(
                'SELECT samples.band, payload FROM samples JOIN snapshot_bands '
                'ON samples.band=snapshot_bands.band WHERE revision=? AND lead=? AND field=?',
                (selection['revision'], middle, field)).fetchone()
            offset = (63 * 2 + 1) * 4
            masked = bytearray(original)
            struct.pack_into('<f', masked, offset, float('nan'))
            db.execute('UPDATE samples SET payload=? WHERE band=? AND lead=? AND field=?',
                       (masked, band, middle, field))
        with ExpandedIndex(copied) as index:
            before = index.query(**selection)
            assert before['counts']['present'] == 368_639
            assert before['counts']['complete_member_ids'] == list(range(63))
            assert before['gap_reasons'][63][middle-1][0] == [None, 'native_mask']

        # Publish a repaired band only in the simulation. Leave the exact
        # earlier pin intact and compare both revisions at the earlier cutoff.
        repair_band = sha256(band.encode() + original + later.encode()).hexdigest()
        with closing(sqlite3.connect(copied)) as db, db:
            run, metadata = db.execute('SELECT run, metadata FROM snapshots WHERE revision=?',
                                       (selection['revision'],)).fetchone()
            meta = json.loads(metadata)
            meta['receipt'] = later
            bands = [row[0] for row in db.execute(
                'SELECT band FROM snapshot_bands JOIN bands ON band=id WHERE revision=? ORDER BY receipt, band',
                (selection['revision'],))]
            bands[bands.index(band)] = repair_band
            repaired = _sha(_encode([meta, bands]))
            db.execute('INSERT INTO bands SELECT ?, ?, parents FROM bands WHERE id=?',
                       (repair_band, later, band))
            db.execute('INSERT INTO samples SELECT ?, lead, field, payload FROM samples WHERE band=?',
                       (repair_band, band))
            db.execute('UPDATE samples SET payload=? WHERE band=? AND lead=? AND field=?',
                       (original, repair_band, middle, field))
            db.execute('INSERT INTO snapshots VALUES (?, ?, ?)', (run, repaired, _encode(meta)))
            db.executemany('INSERT INTO snapshot_bands VALUES (?, ?)', ((repaired, id_) for id_ in bands))
        with ExpandedIndex(copied) as index:
            assert index.query(**selection) == before
            old_cutoff = index.query(**(selection | {'revision': repaired}))
            assert old_cutoff['gap_reasons'][63][middle-1][0][1] == 'late_parent'
            assert old_cutoff['counts']['complete_members'] == 0
            after = index.query(**(selection | {'revision': repaired, 'cutoff': later}))
            assert after['counts']['present'] == 368_640
            assert after['counts']['complete_members'] == 64


def compare_api(database, selection, reference, valid):
    from fastapi.testclient import TestClient
    from poc.map.server.app import create_app
    from . import expanded

    # Retain the normal API and query path, substituting only the local file
    # argument so this check also supports a separately located private cache.
    selected = {key: selection[key] for key in ('run', 'revision', 'cutoff', 'start', 'end')}
    raw = reference['expected']
    count = 0
    with patch.object(expanded, 'ExpandedIndex', side_effect=lambda: ExpandedIndex(database)), \
            TestClient(create_app()) as client:
        coverage = client.get('/avalon/members/coverage')
        assert coverage.status_code == 200 and coverage.headers['cache-control'] == 'no-store'
        snapshot, = [item for item in coverage.json()['snapshots'] if item['revision'] == selection['revision']]
        assert snapshot['leads'] == list(range(1, 361))
        assert snapshot['expires'] == reference['expires'].isoformat()
        assert all(snapshot[key] == selected[key] for key in selected)
        for f, field in enumerate(FIELDS):
            for member in range(64):
                request = dict(selected, cache='expanded', field=field, member=member,
                               cellIds=selection['cell_ids'], statistic='member')
                response = client.post('/avalon/members/profile', json=request)
                assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
                profile = response.json()
                assert profile['units'] == reference['units'][field]
                assert profile['member'] == member and profile['field'] == field
                assert all(profile[key] == selected[key] for key in ('run', 'revision', 'cutoff'))
                assert profile['expires'] == reference['expires'].timestamp()
                assert len(profile['frames']) == len(valid)
                for t, (frame, instant) in enumerate(zip(profile['frames'], valid)):
                    assert frame['valid'] == instant and len(frame['samples']) == 2
                    for s, sample in enumerate(frame['samples']):
                        assert sample == dict(cellId=selection['cell_ids'][s], value=float(raw[member, t, f, s]),
                                              masked=False, reason=None), 'API disagrees with native reference'
                        count += 1
    return count


def digest(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').digest()


def check_expanded(args):
    from m4.cache import CAMPAIGN_CACHE

    ledger_paths = (CAMPAIGN_CACHE.with_name('m4-budget.sqlite'), DEFAULT_DB.with_name('m5-budget.sqlite'))
    ledgers = [path.stat() for path in ledger_paths]

    databases = (args.database, CAMPAIGN_CACHE)
    before = [digest(path) for path in databases]
    started = time.monotonic()
    reference = independent_reference(args.archive, args.bands)
    print(f'PASS independent 960 native chunks and 15 bands in {time.monotonic() - started:.2f} s', flush=True)
    with ExpandedIndex(args.database) as index:
        selection, full, valid = compare_sqlite(index, reference)
        earlier = dict(selection, cutoff=reference['receipts'][0].isoformat(), start=valid[23], end=valid[24])
        first_boundary = index.query(**earlier)
        assert first_boundary['counts']['present'] == 1024
        assert first_boundary['gap_reasons'][63][1][0][1] == 'late_parent'
        expired = index.query(**(earlier | {'cutoff': reference['expires'].isoformat()}))
        assert expired['counts']['present'] == 0
        assert expired['gap_reasons'][63][0][0][0] == 'expired_parent'
        short, = [row for row in index.snapshots()
                  if row['run'] == selection['run'] and row['available_leads'] == list(range(1, 241))]
        unsupported = index.query(**(selection | {'revision': short['revision'],
                                                   'start': valid[239], 'end': valid[240]}))
        assert unsupported['counts']['present'] == 1024
        assert unsupported['gap_reasons'][63][1][0][1] == 'band_not_retained'
        next_hour = (_utc(valid[-1]) + timedelta(hours=1)).isoformat()
        beyond = index.query(**(selection | {'start': next_hour, 'end': next_hour}))
        assert beyond['counts']['present'] == 0
        assert beyond['gap_reasons'][63][0][0][0] == 'lead_not_ready'
    started = time.monotonic()
    with patch.object(_Archive, 'fetch', side_effect=AssertionError('warm replay opened archive')):
        with ExpandedIndex(args.database) as index:
            assert index.query(**selection) == full
    print(f'PASS 368640 SQLite samples, 64 complete paths, cutoff and horizons, '
          f'warm reopen {time.monotonic() - started:.2f} s', flush=True)
    check_repair(args.database, selection)
    print('PASS simulated single-value loss leaves 63 paths and late repair preserves earlier pin', flush=True)
    assert compare_api(args.database, selection, reference, valid) == 368_640
    print('PASS 368640 expanded HTTP values, masks, dates, cell order and native units', flush=True)
    assert [digest(path) for path in databases] == before
    for recorded, path in zip(ledgers, ledger_paths):
        observed = path.stat()
        assert (recorded.st_ino, recorded.st_size, recorded.st_mtime_ns, recorded.st_ctime_ns) == (
            observed.st_ino, observed.st_size, observed.st_mtime_ns, observed.st_ctime_ns)
    print('PASS source databases and ledger write metadata unchanged; network blocked throughout', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--bands', type=Path)
    parser.add_argument('--database', type=lambda value: Path(value).expanduser(), default=DEFAULT_DB)
    parser.add_argument('--rights-verified', action='store_true')
    args = parser.parse_args()
    if (args.archive or args.bands) and not (args.archive and args.bands and args.rights_verified):
        parser.error('expanded replay requires both private directories and confirmed local reuse rights')
    if not __debug__:
        parser.error('verification requires Python assertions')
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')), \
            patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('network forbidden')):
        check_original()
        if args.archive:
            check_expanded(args)


if __name__ == '__main__':
    main()
