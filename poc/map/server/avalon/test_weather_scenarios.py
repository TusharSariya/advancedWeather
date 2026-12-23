from datetime import datetime, timezone
from math import fsum
import os
from unittest import TestCase, skipUnless
from unittest.mock import patch

from fastapi.testclient import TestClient

from poc.map.server.app import create_app
from poc.map.server.avalon import routes
from .timeline_index import stamp


class WeatherScenarioTest(TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def replay(self, case):
        result = self.client.get('/avalon/weather-scenarios', params={'case': case})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        value = result.json()
        self.assertEqual(value['sourceRequests'], 0)
        return value

    def test_fixed_scenario_paths_and_missing_weight(self):
        replay = self.replay('baseline')
        self.assertEqual(replay, self.replay('baseline'))
        self.assertEqual(replay['manifest']['points'], ['stjohns', 'whitbourne'])
        paths = replay['calculation']['paths']
        self.assertEqual({p['identity']['trackId']: p['weight'] for p in paths},
                         {'a': .25, 'b': .25, 'deterministic': .5})
        self.assertEqual(len({p['scenarioId'] for p in paths}), 3)
        for path in paths:
            self.assertRegex(path['scenarioId'], r'^[a-f0-9]{64}$')
            for point in replay['manifest']['points']:
                self.assertEqual([sample['valid'] for sample in path['points'][point]['samples']],
                                 [step['valid'] for step in replay['manifest']['window']])
        slot = replay['calculation']['mixture']['comparison']['whitbourne']['slots'][1]
        self.assertEqual(slot['mass'], {'pass': 0., 'fail': .75, 'unknown': .25})

    def test_summary_only_keeps_native_statistic_without_fabricating_paths(self):
        replay = self.replay('summary')
        self.assertEqual(replay['calculation']['paths'], [])
        self.assertEqual(replay['calculation']['mixture']['status'], 'withheld_no_paths')
        source = replay['manifest']['sources'][0]
        self.assertEqual(source['statistic'], 'ensemble_mean')
        sample = source['series'][0]['slots'][0]['tracks']['mean']
        self.assertEqual(sample['nativeValue'], .525)
        self.assertEqual(replay['calculation']['sources']['wn3']['status'], 'withheld_summary')

    def test_request_has_no_location_layer_revision_or_clock_parameters(self):
        path = '/avalon/weather-scenarios'
        for query in ('case=baseline&case=baseline', 'case=unknown', 'case=baseline&wind=hr',
                      'case=retained&now=2000-01-01', 'case=baseline&coordinates=-52,47'):
            self.assertEqual(self.client.get(f'{path}?{query}').status_code, 400)
        for headers in ({'sec-fetch-site': 'cross-site'}, {'origin': 'https://elsewhere.invalid'}):
            self.assertEqual(self.client.get(f'{path}?case=baseline', headers=headers).status_code, 403)

    def test_invalid_retained_source_cannot_add_weight(self):
        errors = dict(side_effect=ValueError('private detail'))
        with patch.object(routes, '_retained_wn3_scenario', **errors), patch.object(
                routes, '_retained_hrdps_scenario', **errors):
            replay = self.replay('retained')
        self.assertEqual(replay['calculation']['paths'], [])
        self.assertEqual(set(replay['sourceReasons']), {'wn3', 'hrdps'})
        self.assertNotIn('private detail', repr(replay))
        for bad in (float('nan'), -0.1, 1.1, '0.5', True):
            with self.assertRaises(ValueError):
                routes._cloud_sample(bad, '1')

    @skipUnless(os.getenv('SCENARIO_RETAINED') == '1', 'requires live retention of the approved local snapshot')
    def test_current_retained_sources_and_expiry(self):
        replay = self.replay('retained')
        self.assertEqual(replay['sourceReasons'], {})
        self.assertEqual([hour['valid'] for hour in replay['manifest']['window']], routes.RETAINED_SCENARIO_WINDOW)
        self.assertEqual(len(replay['calculation']['paths']), 65)
        self.assertEqual(fsum(p['weight'] for p in replay['calculation']['paths']), 1)
        for source, track_count, ids, weight in zip(replay['manifest']['sources'], (64, 1),
                                                    ([252, 295], [2552475, 2494042]), (.5 / 64, .5)):
            self.assertEqual(len(source['trackIds']), track_count)
            self.assertEqual([s['position']['cellId'] for s in source['series']], ids)
            self.assertIsNone(source['run']['published'])
            self.assertLessEqual(stamp(source['run']['completeReceipt']), stamp(replay['manifest']['cutoff']))
            for series in source['series']:
                self.assertEqual([slot['status'] for slot in series['slots']], ['present'] * 3)
                for slot in series['slots']:
                    for sample in slot['tracks'].values():
                        self.assertEqual(sample['status'], 'value')
                        factor = .01 if source['nativeField']['units'] == '%' else 1
                        self.assertEqual(sample['value'], sample['nativeValue'] * factor)
            paths = [p for p in replay['calculation']['paths'] if p['records'][0]['source'] == source['source']]
            self.assertTrue(all(p['weight'] == weight for p in paths))
        past_expiry = datetime(2040, 1, 1, tzinfo=timezone.utc)
        catalogue, reasons = routes._retained_scenario_inputs(past_expiry)
        self.assertEqual(catalogue, [])
        self.assertEqual(set(reasons), {'wn3', 'hrdps'})
