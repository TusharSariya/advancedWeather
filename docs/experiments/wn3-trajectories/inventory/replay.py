"""Read-only #698 replay. Prints counts and redacted provenance, never values."""
import argparse
import json
import math
import runpy
import time
from datetime import datetime, timedelta, timezone
from importlib import import_module
from unittest.mock import patch

import numpy as np
from numcodecs import Zstd

from avalon import range_cache
from m4.aurora import Reader
from m4.cache import CAMPAIGN_CACHE, Key
from m4.wn3 import native, summary

NATIVE_SOURCE = 'wn3-native-460'
SITES = {'st-johns': 252, 'whitbourne': 295}
DISPLAY = import_module('m4.wn3-display')


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


class CutoffReader:
    def __init__(self, reader, cutoff):
        self.reader = reader
        self.cutoff = cutoff

    def catalogue(self, **kwargs):
        # Keep the same keys so the extractor reaches the record-level cutoff.
        return self.reader.catalogue(**kwargs)

    def get(self, key):
        return self.reader.get(key, cutoff=self.cutoff)


def preflight(reader):
    for source in (NATIVE_SOURCE, DISPLAY.SOURCE, 'wn3-access-460'):
        rows = reader.catalogue(source=source)
        if not rows or any(row['expires'] <= time.time() for row in rows):
            raise SystemExit(f'Required {source} catalogue is absent or expired')


def inventory(reader):
    result = native.extract_native(reader)
    rows = reader.catalogue(source=NATIVE_SOURCE)
    records = [reader.get(Key(**row['key'])) for row in rows]
    assert all(record is not None for record in records)
    used = {record['digest']: record for record in records if record['digest'] in result['digests']}
    assert len(used) == len(result['digests']) == 25
    by_field = {record['key']['field']: record for record in records}
    metadata = json.loads(by_field[native.P + 'zarr.json']['payload'])
    layout = metadata['consolidated_metadata']['metadata']

    def axis(name):
        variable = native.R + name
        record, = [r for f, r in by_field.items() if f.startswith(variable + '/c/0-axis-')]
        return np.frombuffer(Zstd().decode(record['payload']),
                             dtype=layout['res_0p1/' + name]['data_type'])

    lat, lon = axis('lat'), axis('lon')
    sentinel, = [r for f, r in by_field.items() if f.startswith('zarr/sentinels/')]
    readiness = json.loads(sentinel['payload'])
    init_position = 26064
    assert axis('is_processed')[init_position] == 1
    assert all(record['key']['release'] is None for record in used.values())
    display_row, = reader.catalogue(source=DISPLAY.SOURCE)
    stored = reader.get(Key(**display_row['key']))
    projection = json.loads(stored['payload'])
    assert projection['members'] == result['members']
    assert projection['leads'] == result['leads']
    assert projection['initialization'] == result['initialization']
    assert projection['receipt'] == result['receipt'] <= stored['receipt']
    assert projection['release'] is None
    assert projection['expires'] == result['expires'] == stored['expires']
    assert projection['digests'] == result['digests'] == stored['rights']['parents']

    parent_prefixes = {'metadata': by_field[native.P + 'zarr.json']['digest'][:12],
                       'sentinel': sentinel['digest'][:12]}
    for name in ('init_time', 'lead_time', 'sample', 'lat', 'lon', 'is_processed', 'max_lead_hours'):
        record, = [r for f, r in by_field.items() if f.startswith(native.R + name + '/c/0-axis-')]
        parent_prefixes[name] = record['digest'][:12]
    for field in result['arrays']:
        shard = native.R + field + '/c/26064/0/1/3/8'
        inner, = [r for f, r in by_field.items() if f.startswith(shard + '-inner-')]
        parent_prefixes[field] = dict(index=by_field[shard + '-suffix']['digest'][:12],
                                      payload=inner['digest'][:12])

    valid_times = [(datetime.fromisoformat(result['initialization']) + timedelta(hours=lead)).isoformat()
                   for lead in result['leads']]
    sites = {}
    for site, cell_index in SITES.items():
        y, x = result['sites'][site]
        latitude, longitude = float(lat[1350 + y]), float(lon[3060 + x]) - 360
        cell = projection['cells'][cell_index]
        assert math.isclose(latitude, cell['lat'], abs_tol=2e-5)
        assert math.isclose(longitude, cell['lon'], abs_tol=2e-5)
        sites[site] = dict(chunk_row=y, chunk_column=x, cell_index=cell_index,
                           lat=round(latitude, 1), lon=round(longitude, 1))

    western_cells = {cell['index'] for cell in projection['cells'] if cell['lon'] < -54}
    assert len(western_cells) == 105
    members = set(result['members'])
    complete_ids = members.copy()
    coverage = []
    comparisons = 0
    for field, array in result['arrays'].items():
        units = layout['res_0p1/' + field]['attributes']['units']
        field_ids = members.copy()
        for hour, valid in enumerate(valid_times):
            pair = members.copy()
            present = {}
            for site, cell_index in SITES.items():
                y, x = result['sites'][site]
                values = array[:, hour, y, x]
                finite_ids = set()
                for member, expected in zip(result['members'], values, strict=True):
                    actual = projection['fields'][field][member][hour][cell_index]
                    expected_value = float(expected) if np.isfinite(expected) else None
                    assert actual == expected_value
                    comparisons += 1
                    if actual is not None:
                        finite_ids.add(member)
                present[site] = len(finite_ids)
                pair.intersection_update(finite_ids)
            field_ids.intersection_update(pair)
            for member in projection['fields'][field]:
                masked = {i for i, value in enumerate(member[hour]) if value is None}
                assert masked == western_cells
            crop_masked = len(western_cells) * len(members)
            coverage.append(dict(field=field, units=units, valid=valid, lead=result['leads'][hour],
                                 expected_per_town=len(members), present_finite=present,
                                 paired_ids=len(pair), projected_masked_cells=crop_masked))
        complete_ids.intersection_update(field_ids)

    receipt = datetime.fromisoformat(result['receipt'])
    early = (receipt - timedelta(microseconds=1)).isoformat()
    early_reader = CutoffReader(reader, early)
    late_parents = sum(early_reader.get(Key(**record['key'])) is None for record in used.values())
    assert late_parents > 0
    try:
        native.extract_native(early_reader)
    except ValueError as exception:
        # Existing decoder groups no record at cutoff with expired records.
        assert str(exception) == 'expired retained object'
    else:
        raise AssertionError('one-microsecond-early decision qualified')
    eligible = native.extract_native(CutoffReader(reader, receipt.isoformat()))
    assert eligible['digests'] == result['digests']

    summary_only = '2026-12-23T00:00:00+00:00'
    with patch.object(summary, 'campaign_cache', return_value=reader):
        assert all(summary.view(summary_only, field, 'mean')['status'] == 'available'
                   for field in result['arrays'])
    assert all(DISPLAY.view(summary_only, field)['status'] == 'unavailable'
               for field in result['arrays'])

    index = range_cache.catalogue()
    timeline = {}
    runs = set()
    for item in index['records']:
        if item['model'] != 'wn' or item['statistic'] != 'mean':
            continue
        hours = {valid for valid in item['cachedTimes']
                 if index['start'] <= valid <= '2027-01-06T00:00:00Z'}
        if hours:
            timeline.setdefault(item['field'], set()).update(hours)
            runs.add(item['initialization'])
    timeline = {field: len(hours) for field, hours in timeline.items()}
    assert len(runs) > 1
    assert len(timeline) == 8 and set(timeline.values()) == {363}
    assert comparisons == 3072 and len(complete_ids) == 64

    print(json.dumps(dict(
        status='retained evidence replayed',
        initialization=result['initialization'], grid='res_0p1', sites=sites,
        member_ids=result['members'], leads=result['leads'], coverage=coverage,
        native_comparisons=comparisons, complete_paired_paths=len(complete_ids),
        native_catalogue_count=len(rows), native_parent_count=len(used),
        unavailable_native_catalogue_records=0,
        provider_release=None, sentinel_created=readiness.get('timeCreated'),
        is_processed=True, max_lead_hours=int(axis('max_lead_hours')[init_position]),
        complete_receipt=receipt.isoformat(), projection_stored_receipt=stored['receipt'],
        expires=iso(result['expires']),
        projection_revision_prefix=stored['digest'][:12],
        parent_sha256_prefixes=parent_prefixes,
        cutoff_before_complete=early, parents_excluded_before_complete=late_parents,
        paired_paths_before_complete=0,
        paired_paths_at_complete=len(complete_ids),
        summary_only_hour=summary_only, summary_only_paired_paths=0,
        timeline_mean_coverage=timeline, timeline_candidate_run_initializations=sorted(runs),
    ), indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native-check', action='store_true',
                        help='run the existing native checker with read-only cache access')
    args = parser.parse_args()
    reader = Reader(CAMPAIGN_CACHE)
    preflight(reader)
    if args.native_check:
        with (patch('m4.cache.campaign_cache', return_value=reader),
              patch.object(native, 'campaign_cache', return_value=reader),
              patch.object(summary, 'campaign_cache', return_value=reader)):
            runpy.run_module('m4.wn3.check_native', run_name='__main__')
    else:
        inventory(reader)


if __name__ == '__main__':
    main()
