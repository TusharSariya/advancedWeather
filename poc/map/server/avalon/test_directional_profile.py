"""Check the horizon and cloud context contracts without acquiring data."""

from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from . import cell_profile as api, geometry
from .event_geometry import EventSpec, PUBLIC_SITES

SITE = PUBLIC_SITES['whitbourne']
VALID = '2026-12-23T06:00:00Z'
CUTOFF = '2026-12-23T01:00:00Z'
NOW = datetime(2026, 12, 23, 3, 40, tzinfo=timezone.utc)
SPEC = EventSpec('jupiter', SITE, CUTOFF, VALID, VALID)
REPORT = Path(__file__).resolve().parents[4] / 'docs/experiments/directional-visibility/horizon'


def synthetic_sector():
    return dict(site=asdict(SITE), valid_utc=VALID, bearing_deg=90, convention=geometry.AIRLESS,
                bounds_deg=[.495, .591], gaps=[], source='Synthetic ridge enclosure')


def synthetic_trace():
    point = dict(site=SITE.id, valid_utc=VALID, azimuth_deg=90, convention=geometry.AIRLESS,
                 source='Synthetic ray', altitude_deg=.55)
    sector = synthetic_sector()
    return [
        geometry.horizon_trace(SITE, 'jupiter', VALID, point, sector),
        geometry.horizon_trace(SITE, 'jupiter', VALID, point | {'altitude_deg': .60}, sector),
        geometry.horizon_trace(SITE, 'jupiter', VALID, point | {'altitude_deg': .60},
                               sector | {'gaps': ['unsampled_bearing_sector']}),
    ]


class DirectionalProfile(TestCase):
    def test_uncertain_clear_and_missing_sector(self):
        rows = synthetic_trace()
        self.assertEqual([row['status'] for row in rows], ['uncertain', 'clear', 'unknown'])
        self.assertEqual(rows, json.loads((REPORT / 'synthetic-trace.json').read_text()))
        sector = synthetic_sector()
        for update in ({'site': asdict(PUBLIC_SITES['st-johns'])}, {'bearing_deg': 91},
                       {'valid_utc': CUTOFF}, {'convention': 'refracted'},
                       {'site': sector['site'] | {'height_datum': 'CGVD2013'}}):
            trace = geometry.horizon_trace(SITE, 'jupiter', VALID, rows[1]['position'], sector | update)
            self.assertEqual(trace['status'], 'unknown')
            self.assertEqual(trace['gaps'], ['missing_terrain_sector'])

    def test_only_exact_matching_december_approximation(self):
        point, _ = geometry.directional_position(SPEC, VALID, 'reference', NOW)
        self.assertTrue(point['source'].startswith('#387'))
        self.assertEqual(point['site'], SITE.id)
        self.assertIsNone(geometry.directional_position(SPEC, VALID, 'replay', NOW)[0])
        for valid in ('2026-12-23T01:00:00Z', '2026-12-23T06:01:00Z'):
            spec = EventSpec('jupiter', SITE, CUTOFF, valid, valid)
            with patch.object(api, '_directional_frame') as read:
                result = api.directional_profile(spec, valid, 'reference', now=NOW)
                self.assertIsNone(result['horizon']['position'])
                self.assertEqual(result['cloud']['cells'], [])
                read.assert_not_called()

    def test_native_polygons_gap_and_mask_with_exact_time(self):
        cells = [
            dict(index=1, corners=[[-53.6, 47.3], [-53.5, 47.3], [-53.5, 47.6], [-53.6, 47.6]],
                 value=0),
            dict(index=2, corners=[[-53.5, 47.3], [-53.4, 47.3], [-53.4, 47.6], [-53.5, 47.6]],
                 value=None),
        ]
        frame = dict(cells=cells, source='HRDPS', field='cloud', units='%',
                     statistic='deterministic', valid=VALID, initialization='2026-12-22T18:00:00Z',
                     receipt=CUTOFF, expires=NOW.timestamp() + 60)
        point = dict(site=SITE.id, valid_utc=VALID, azimuth_deg=90, altitude_deg=.55,
                     convention=geometry.AIRLESS)
        with (patch.object(api, '_directional_frame', return_value=frame),
              patch.object(geometry, 'directional_position', return_value=(point, None)),
              patch.object(api, 'frame_grid_version', return_value='fixture')):
            cloud = api.directional_profile(SPEC, VALID, 'reference', now=NOW)['cloud']
            self.assertEqual(cloud['overhead'], dict(cell_id=1, cloud_percent=0, gap=None))
            self.assertEqual([r['gap'] for r in cloud['cells']], [None, 'masked_cell', 'outside_grid'])
            self.assertEqual(cloud['cells'][-1]['end_m'], 100_000)
            self.assertEqual(cloud['interception'], 'unknown')
            frame['parentReceipts'] = [VALID]
            self.assertEqual(api.directional_profile(SPEC, VALID, 'reference', now=NOW)
                             ['cloud']['status'], 'after_cutoff')
            frame.pop('parentReceipts')
            frame['valid'] = CUTOFF
            self.assertEqual(api.directional_profile(SPEC, VALID, 'reference', now=NOW)
                             ['cloud']['status'], 'time_mismatch')
            frame['valid'] = VALID
            frame['expires'] = NOW.timestamp()
            self.assertEqual(api.directional_profile(SPEC, VALID, 'reference', now=NOW)
                             ['cloud']['status'], 'expired')

    def test_route_january_reference_cannot_display_december_cloud(self):
        client = TestClient(create_app())
        params = dict(site=SITE.id, target='jupiter', selected='2027-01-10T02:30:00Z',
                      cutoff=CUTOFF, mode='reference')
        with patch.object(api, '_directional_frame', return_value={'why': 'Missing'}) as read:
            response = client.get('/avalon/direction', params=params)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['cloud']['cells'], [])
            self.assertEqual(response.json()['horizon']['position']['source'], 'NASA/JPL Horizons')
            read.assert_called_once_with(params['selected'])
            self.assertEqual(client.get('/avalon/direction', params=params | {'coordinates': '0,0'})
                             .status_code, 400)

    @skipUnless(os.environ.get('DIRECTION_RETAINED') == '1', 'Optional retained campaign check')
    def test_retained_public_town_trace(self):
        result = api.directional_profile(SPEC, VALID, 'reference')
        self.assertEqual(result['horizon']['status'], 'unknown')
        cloud = result['cloud']
        self.assertEqual(cloud['status'], 'available')
        self.assertEqual(cloud['interception'], 'unknown')
        self.assertEqual(cloud['overhead']['cell_id'], 2494042)
        self.assertAlmostEqual(cloud['overhead']['cloud_percent'], 62.35)
        self.assertEqual(cloud['cells'][0]['cell_id'], 2494042)
        self.assertAlmostEqual(cloud['cells'][-1]['end_m'], 100_000)
        self.assertEqual(len(cloud['cells']), 47)
        self.assertTrue(all(row['gap'] is None for row in cloud['cells']))
        self.assertEqual(cloud['evidence']['source'], 'HRDPS')

        # Compare the weather shown by the profile against the cache's original GRIB
        # decode, independent of the stored projection's values and metadata.
        from .hr_full import project

        version = api.fingerprint()
        self.assertIsNone(version[1], 'required immutable snapshot has a WAL')
        native = project('cloud', 12, api._ImmutableDirectionReader(api.CAMPAIGN_CACHE))
        self.assertEqual(api.fingerprint(), version)
        native_values = {cell['index']: cell['value'] for cell in native['cells']}
        for row in [cloud['overhead'], *cloud['cells']]:
            self.assertEqual(row['cloud_percent'], native_values[row['cell_id']])
