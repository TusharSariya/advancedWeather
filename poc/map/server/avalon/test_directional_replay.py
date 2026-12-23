"""Check the versioned directional replay at the main app entry point."""

from datetime import datetime
import os
from unittest import TestCase, skipUnless

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from . import cell_profile


class DirectionalReplayTest(TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def request(self, scenario):
        response = self.client.get('/avalon/directional-replay', params={'scenario': scenario})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def test_fixed_sightlines_and_method_identities(self):
        trace = self.request('bank')
        self.assertEqual(trace['version'], 'avalon-directional-replay/v1')
        self.assertEqual(trace['evidence_kind'], 'simulation')
        self.assertEqual(trace['units']['slant_distance'], 'm')
        first, second = trace['rows']
        for row, when, bearing, altitude in (
            (first, '2027-01-10T00:00:00Z', 78.7, 8.4),
            (second, '2027-01-10T01:30:00Z', 95.1, 23.6),
        ):
            self.assertEqual(row['valid_utc'], when)
            self.assertEqual(row['weather']['valid_utc'], when)
            self.assertEqual(row['weather']['eligibility'], 'available')
            self.assertEqual(row['horizon']['status'], 'clear')
            self.assertEqual(row['horizon']['position']['azimuth_deg'], bearing)
            self.assertEqual(row['horizon']['position']['altitude_deg'], altitude)
            self.assertEqual(row['zenith']['transmission'], 1)
            self.assertEqual(row['zenith']['support'][0]['segment']['cell_id'], 'overhead')
            keys = [m['key'] for m in row['methods']]
            self.assertEqual([k['instrument'] for k in keys], ['visual', 'camera', 'telescope'])
            for key in keys:
                self.assertEqual(tuple(key[k] for k in ('snapshot', 'site', 'target', 'scenario', 'start_utc')),
                                 (trace['snapshot'], 'whitbourne', 'jupiter', 'bank', when))
            self.assertEqual((datetime.fromisoformat(keys[1]['end_utc'])
                              - datetime.fromisoformat(when)).total_seconds(), 4)
        bank = next(segment for segment in first['path']['support']
                    if segment['segment']['cell_id'] == 'bank')
        self.assertEqual(bank['segment']['cloud_layers'], ['low'])
        self.assertAlmostEqual(bank['known_optical_depth'], 1011.347, places=3)
        self.assertEqual(first['path']['transmission'], 0)
        self.assertEqual([(m['status'], m['limiting_reason']) for m in first['methods']],
                         [('fail', 'opaque_cloud_path')] * 3)
        self.assertEqual(second['path']['transmission'], 1)
        self.assertEqual([(m['status'], m['limiting_reason']) for m in second['methods']],
                         [('pass', 'criteria_met'), ('unknown', 'missing_exposure_coverage'),
                          ('unknown', 'blur_unknown')])
        self.assertIsNone(second['methods'][1]['exposure'][1]['sample'])

    def test_loss_of_support_preserves_unknown(self):
        for scenario, gap in (('masked-bank', 'masked_cell'), ('late-receipt', 'after_cutoff')):
            with self.subTest(scenario=scenario):
                row = self.request(scenario)['rows'][0]
                self.assertEqual([m['status'] for m in row['methods']], ['unknown'] * 3)
                self.assertIsNone(row['path']['intersects_cloud'])
                self.assertIsNone(row['path']['transmission'])
                self.assertEqual(row['path']['transmission_bounds'], [0, 1])
                support = [item['segment'] for item in row['path']['support']]
                bank = next(item for item in support if item['cell_id'] == 'bank')
                self.assertEqual(bank['grid_gap'], gap)
                self.assertEqual(bank['cloud_layers'], [])
                expected_late = scenario == 'late-receipt'
                self.assertEqual(row['weather']['complete_receipt_utc'] > row['weather']['cutoff_utc'],
                                 expected_late)
                self.assertEqual(row['zenith']['transmission'], None if expected_late else 1)

    def test_rejects_unbounded_and_location_inputs(self):
        for query in ('scenario=arbitrary', 'scenario=bank&scenario=bank',
                      'scenario=bank&latitude=0', 'scenario=bank&target=moon'):
            self.assertEqual(self.client.get('/avalon/directional-replay?' + query).status_code, 400)
        self.assertEqual(self.client.get('/avalon/directional-replay?scenario=bank',
                                         headers={'sec-fetch-site': 'cross-site'}).status_code, 403)

    @skipUnless(os.environ.get('DIRECTION_RETAINED') == '1', 'Optional immutable cache comparison')
    def test_retained_sqlite_native_decode_to_api(self):
        from .hr_full import project

        before = cell_profile.fingerprint()
        self.assertIsNotNone(before[0])
        self.assertIsNone(before[1], 'required immutable snapshot has a WAL')
        trace = self.request('retained')
        self.assertEqual(trace['evidence_kind'], 'retained-context')
        row, = trace['rows']
        self.assertEqual(row['valid_utc'], '2026-12-23T06:00:00Z')
        self.assertEqual(row['horizon']['position']['source'],
                         '#387 analytic two-body approximation v1; unverified precision')
        self.assertFalse(row['horizon']['position']['replay_eligible'])
        self.assertIsNone(row['path'])
        self.assertEqual([method['status'] for method in row['methods']], ['unknown'] * 3)

        context = row['cloud_context']
        self.assertEqual((context['model'], context['units'], context['status']),
                         ('HRDPS', '%', 'available'))
        native = project('cloud', 12, cell_profile._ImmutableDirectionReader(cell_profile.CAMPAIGN_CACHE))
        self.assertEqual(datetime.fromisoformat(native['valid']), datetime.fromisoformat(row['valid_utc']))
        self.assertEqual(native['units'], '%')
        values = {cell['index']: cell['value'] for cell in native['cells']}
        for cell in [context['overhead'], *context['cells']]:
            self.assertIsNone(cell['gap'])
            self.assertEqual(cell['cloud_percent'], values[cell['cell_id']])
        self.assertEqual(context['overhead']['cell_id'], 2494042)
        self.assertAlmostEqual(context['overhead']['cloud_percent'], 62.35)
        self.assertEqual(len(context['cells']), 47)
        self.assertEqual(context['cells'][-1]['end_m'], 100_000)
        self.assertIsNone(row['weather']['release_utc'])
        self.assertLess(row['weather']['receipt_utc'], row['weather']['complete_receipt_utc'])
        self.assertLess(row['weather']['complete_receipt_utc'], row['weather']['cutoff_utc'])
        self.assertEqual(cell_profile.fingerprint(), before)
