"""Exercise the local Trip host, strict settings and offline retained replay."""

import os
from socket import socket
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from .routes import _trip_v4_retained
from .test_v4_decision import settings


PATH = '/avalon/trip-v4'


def paired(result, left='drive', right='home'):
    return next(row for row in result['comparisons'] if (row['candidate'], row['rival']) == (left, right))


class V4TripTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(socket, 'connect', side_effect=AssertionError('offline Trip replay')))
        self.client = TestClient(create_app())

    def replay(self, options=None):
        response = self.client.post(PATH, json=options or settings())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def test_gap_controls_use_real_paired_results(self):
        opening = self.replay()['opening']
        self.assertEqual(paired(opening['unknown'])['utility'], [-1.08, .92])
        self.assertEqual(opening['unknown']['status'], 'abstain')
        self.assertEqual(opening['unknown']['reversals'][0]['massAtTie'], .54)
        self.assertEqual(paired(opening['bounded'])['utility'], [.12, .52])
        self.assertEqual(opening['bounded']['winner'], 'drive')
        self.assertEqual(opening['bounded']['limitingRival'], 'home')
        self.assertFalse(opening['bounded']['clearsSwitchHurdle'])
        control = opening['samplingControl']
        self.assertAlmostEqual(control['samplingAllowance'], .1324, places=4)
        self.assertLess(paired(control)['adjustedLower'], 0)
        self.assertIsNone(control['winner'])

    def test_adaptive_burdens_history_and_same_stop_baselines(self):
        first = self.replay()['adaptive']
        self.assertEqual(set(first['decision']['policies']), {'home', 'delayed', 'drive', 'recheck', 'continue', 'return'})
        for opening in ('early', 'late'):
            rows = {row['history']: row for row in first['choices'] if row['opening'] == opening}
            self.assertEqual((rows['received']['signal'], rows['received']['action']), ('opening-update', 'continue'))
            self.assertEqual((rows['late']['signal'], rows['late']['action']), ('stale', 'return'))
            self.assertEqual((rows['absent']['signal'], rows['absent']['action']), ('absent', 'return'))
            self.assertEqual((rows['uninformative']['signal'], rows['uninformative']['action']), ('uninformative', 'return'))
            self.assertEqual([rows[key]['driveHours'] for key in ('received', 'late', 'absent')], [1, .4, .4])
            self.assertTrue(all(row['waitHours'] == .1 for row in rows.values()))
        self.assertEqual(first['decision']['expected']['delayed']['wait'], [1 / 6, 1 / 6])
        previous = paired(first['decision'], 'recheck', 'home')['utility']
        options = settings()
        options['preferences']['prices']['wait'] = 1
        priced = self.replay(options)['adaptive']['decision']
        self.assertAlmostEqual(paired(priced, 'recheck', 'home')['utility'][0], previous[0] - .1)
        self.assertEqual(paired(priced, 'recheck', 'continue')['components']['wait'], [0, 0])
        options['timing']['maxOutboundDriveSeconds'] = 1200
        limited = self.replay(options)['adaptive']
        self.assertEqual(limited['decision']['policies']['drive'], 'outbound-cap')
        self.assertTrue(all(row['action'] == 'return' for row in limited['choices']))
        options['timing']['maxOutboundDriveSeconds'] = 600
        excluded = self.replay(options)['adaptive']
        self.assertEqual(excluded['stopGap'], 'outbound-cap')
        self.assertEqual(excluded['choices'], [])

    def test_observing_settings_change_the_full_decision(self):
        options = settings()
        options['preferences']['switchHurdle'] = .10
        self.assertTrue(self.replay(options)['opening']['bounded']['clearsSwitchHurdle'])
        options['preferences']['prices']['drive'] = .24
        changed = self.replay(options)['opening']['bounded']
        self.assertIsNone(changed['winner'])
        self.assertEqual(paired(changed)['utility'], [-.04, .36])
        options['timing']['mode'] = 'scheduled'
        changed = self.replay(options)['opening']['bounded']
        self.assertEqual(paired(changed)['utility'], [-.64, -.44])
        options['preferences']['prices'] = None
        unpriced = self.replay(options)['opening']['bounded']
        self.assertIsNone(paired(unpriced)['utility'])
        self.assertIsNone(unpriced['winner'])

    def test_private_transport_and_malformed_options(self):
        payload = settings()
        for options in (
            dict(payload, latitude=47), dict(payload, version=True), dict(payload, version=2),
            dict(payload, timing=dict(payload['timing'], minimumContinuousSeconds=-1)),
            dict(payload, timing=dict(payload['timing'], maxOutboundDriveSeconds=True)),
            dict(payload, timing=dict(payload['timing'], deadline='private')),
            dict(payload, assumptions={'pathModels': ['stationary', 'stationary']}),
        ):
            with self.subTest(options=options):
                self.assertEqual(self.client.post(PATH, json=options).status_code, 400)
        self.assertEqual(self.client.post(PATH, json=payload, headers={'Origin': 'https://example.invalid'}).status_code, 403)
        self.assertEqual(self.client.post(PATH + '?site=private', json=payload).status_code, 400)
        self.assertEqual(self.client.post(PATH, content='x' * 2050,
                                         headers={'Content-Type': 'application/json'}).status_code, 413)
        self.assertEqual(self.client.post(PATH, content='{"version":1,"version":1}',
                                         headers={'Content-Type': 'application/json'}).status_code, 400)

    def test_stale_pin_is_unavailable_without_replaying(self):
        expired = dict(run='2026-12-01T00:00Z', receipt='2026-12-01T08:00Z', expires='2026-12-02T00:00Z',
                       available_leads=list(range(1, 361)),
                       cells=[{'alias': 'st-johns'}, {'alias': 'whitbourne'}])
        with patch('m4.wn3.expanded.ExpandedIndex', autospec=True) as index:
            db = index.return_value.__enter__.return_value
            db.snapshots.return_value = [expired]
            result = _trip_v4_retained(settings())
            self.assertEqual(result['status'], 'unavailable')
            self.assertNotIn('decision', result)
            db.query.assert_not_called()

    def test_retained_cloud_stays_separate_from_trip_outcome(self):
        if os.environ.get('AVALON_CHECK_RETAINED') != '1':
            self.skipTest('opt-in read-only cache verification')
        options = settings()
        options['assumptions']['pathModels'].append('advected-wide')
        retained = self.replay(options)['retained']
        self.assertEqual(retained['status'], 'available')
        self.assertEqual(retained['anchors'], ['st-johns', 'whitbourne'])
        replay = retained['decision']
        self.assertEqual(replay['support']['pairedInputMass'], 36 / 64)
        self.assertEqual(replay['support']['pairedMissingMass'], 28 / 64)
        self.assertIn('advected-wide', replay['support'])
        self.assertEqual(replay['cases']['stationary']['missingMass'], 1)
        self.assertIsNone(replay['winner'])
        options['timing']['minimumContinuousSeconds'] = 2700
        unsupported = self.replay(options)['retained']['decision']
        self.assertIsNone(unsupported['winner'])
        self.assertEqual(unsupported['policies']['real-trip'], 'unresolved')
