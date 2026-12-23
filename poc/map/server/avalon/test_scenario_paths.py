import json
import unittest
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from avalon.scenario_inputs import build_manifest
from avalon.scenario_paths import build_paths
from avalon.timeline_index import stamp, utc

EXPERIMENTS = Path(__file__).resolve().parents[4] / 'docs/experiments'


class ScenarioPathsTest(unittest.TestCase):
    def setUp(self):
        baseline = json.loads((EXPERIMENTS / 'm3/members/fixture.json').read_text())
        fixture = json.loads((EXPERIMENTS /
                              'avalon/weather-scenarios/mixture/synthetic-cloud.json').read_text())
        self.threshold = fixture['clear_at_or_below']
        self.assignments = fixture['assignments']
        self.mask = fixture['inland_mask']
        self.late_receipt = fixture['late_repair_receipt']
        self.window = [utc(stamp(baseline['expected'][0][1]) + timedelta(hours=lead))
                       for lead in baseline['leads']]
        self.field = dict(meaning='cloud_cover', layer='total', units='1',
                          cadenceSeconds=3600, timeSupport='instant')
        self.request = dict(sources=['wn3', 'hrdps'], field=self.field,
                            points=list(baseline['sites']), valid_times=self.window,
                            cutoff=baseline['decision'], now='2030-01-01T05:00:00Z',
                            evidence=fixture['evidence'])
        self.catalogue = []
        for name, model, tracks in [('wn3', 'WeatherNext 3', ['a', 'b']),
                                    ('hrdps', 'HRDPS', ['deterministic'])]:
            package = baseline['packages'][0]
            revision = package['identity']['revision']
            receipt = package['manifest']['complete_receipt_at']
            expires = '2030-01-02T00:00:00Z'
            grid = f'synthetic-{name}'
            field = dict(self.field, statistic='member' if name == 'wn3' else 'deterministic',
                         trackIds=tracks, gridVersion=grid,
                         locations={point: dict(status='located', gridVersion=grid, cellId=index,
                                                center=[lon, lat])
                                    for index, (point, (lat, lon)) in enumerate(baseline['sites'].items())},
                         steps=[dict(interval=[valid, valid],
                                     samples={point: {} for point in baseline['sites']})
                                for valid in self.window])
            for track in tracks:
                rows = next((p['rows'] for p in baseline['packages']
                             if p['identity']['member'] == track), package['rows'])
                inland = [row for row in rows if row['site'] == 'whitbourne']
                coastal = [row for row in rows if row['site'] != 'whitbourne']
                for row in coastal + inland[::-1]:
                    index = row['lead'] - 1
                    value = fixture['cloud_fraction_by_track_in_lead_order'][track][index]
                    field['steps'][index]['samples'][row['site']][track] = dict(value=value, mask=None)
            self.catalogue.append(dict(source=name, model=model, initialization=package['identity']['run'],
                                       revision=revision, published=package['manifest']['issued_at'],
                                       ready=True, receiptVerified=True, receipt=receipt, expires=expires,
                                       parents=[dict(id=f'synthetic-{name}-record', receiptVerified=True,
                                                     receipt=receipt, expires=expires)], fields=[field]))

    def result(self, manifest=None):
        manifest = build_manifest(self.catalogue, **self.request) if manifest is None else manifest
        return build_paths(manifest, assignments=self.assignments, clear_at_or_below=self.threshold)

    def test_fixed_weights_and_no_hourly_member_switching(self):
        manifest = build_manifest(self.catalogue, **self.request)
        baseline = self.result(manifest)
        self.assertEqual(baseline['schemaVersion'], 1)
        self.assertEqual({p['identity']['trackId']: p['weight'] for p in baseline['paths']},
                         {'a': 0.25, 'b': 0.25, 'deterministic': 0.5})
        self.assertEqual(baseline['paths'][0]['records'][0]['run']['parents'][0]['id'],
                         'synthetic-hrdps-record')
        for point in self.request['points']:
            combined = baseline['mixture']['comparison'][point]
            self.assertEqual(combined['wholeWindow'], {'pass': 0, 'fail': 1, 'unknown': 0})
            self.assertEqual([slot['mass']['pass'] for slot in combined['slots']], [0.25] * 3)
            weather_next = baseline['sources']['wn3']['comparison'][point]
            self.assertEqual([slot['mass']['pass'] for slot in weather_next['slots']], [0.5] * 3)
            self.assertEqual(weather_next['wholeWindow']['fail'], 1)
            self.assertEqual(baseline['families']['hrdps'][point]['wholeWindow']['fail'], 1)

        # Independently reverse serialized inland slots to exercise the UTC join.
        for source in manifest['sources']:
            source['series'][1]['slots'].reverse()
        manifest['sources'].reverse()
        self.assertEqual(self.result(manifest), baseline)

    def test_duplicate_feed_does_not_change_weights(self):
        baseline = self.result()
        alias = deepcopy(self.catalogue[0])
        alias['source'] = 'mirror'
        self.catalogue.append(alias)
        self.request['sources'].append('mirror')
        self.assignments['mirror'] = self.assignments['wn3']
        repeated = self.result()
        self.assertEqual(repeated['mixture'], baseline['mixture'])
        self.assertEqual(repeated['families'], baseline['families'])
        self.assertEqual(len(repeated['paths']), 3)
        self.assertEqual([record['source'] for record in repeated['paths'][1]['records']], ['mirror', 'wn3'])
        alias['fields'][0]['steps'][0]['samples']['st_johns']['a']['value'] = 0.9
        with self.assertRaisesRegex(ValueError, 'conflicting samples'):
            self.result()

    def test_mask_and_late_repair(self):
        original = self.catalogue[0]
        repair = deepcopy(original)
        sample = original['fields'][0]['steps'][self.mask['lead'] - 1]['samples']
        sample[self.mask['point']][self.mask['track']]['mask'] = self.mask['reason']
        masked = self.result()
        repair.update(revision='repair', receipt=self.late_receipt)
        self.catalogue.append(repair)
        self.assertEqual(self.result(), masked)
        point = self.mask['point']
        track_b = next(path for path in masked['paths'] if path['identity']['trackId'] == 'b')
        self.assertEqual(track_b['points'][point]['samples'][1]['mask'], self.mask['reason'])
        self.assertEqual(track_b['points'][point]['outcome'], 'fail')
        combined = masked['mixture']['comparison'][point]
        self.assertEqual(combined['slots'][1]['mass'], {'pass': 0, 'fail': 0.75, 'unknown': 0.25})
        self.assertEqual(combined['wholeWindow'], {'pass': 0, 'fail': 1, 'unknown': 0})
        self.request['cutoff'] = self.late_receipt
        later = self.result()
        self.assertEqual(later['mixture']['comparison'][point]['slots'][1]['mass']['unknown'], 0)
        self.assertEqual(next(p for p in later['paths'] if p['identity']['trackId'] == 'b')
                         ['identity']['revision'], 'repair')

    def test_mask_can_leave_the_whole_window_unknown(self):
        field = self.catalogue[0]['fields'][0]
        for step in field['steps']:
            step['samples']['whitbourne']['b']['value'] = 0.2
        del field['steps'][1]['samples']['whitbourne']['b']
        result = self.result()
        combined = result['mixture']['comparison']['whitbourne']
        self.assertEqual(combined['wholeWindow'], {'pass': 0, 'fail': 0.75, 'unknown': 0.25})
        track_b = next(path for path in result['paths'] if path['identity']['trackId'] == 'b')
        self.assertEqual(track_b['points']['whitbourne']['samples'][1]['status'], 'missing_sample')

    def test_provider_identity_is_separate_even_with_shared_record_ancestry(self):
        related = deepcopy(self.catalogue[0])
        related['source'] = 'related'
        self.catalogue.append(related)
        self.request['sources'].append('related')
        self.assignments['related'] = dict(provider='Synthetic provider', family='weathernext')
        paths = self.result()['paths']
        member_a = [path for path in paths if path['identity']['trackId'] == 'a']
        self.assertEqual({p['identity']['provider']: p['weight'] for p in member_a},
                         {'Google': 0.125, 'Synthetic provider': 0.125})
        parent_ids = {p['records'][0]['run']['parents'][0]['id'] for p in member_a}
        self.assertEqual(parent_ids, {'synthetic-wn3-record'})

    def test_family_sensitivity(self):
        self.assignments['hrdps']['family'] = 'shared'
        self.assignments['wn3']['family'] = 'shared'
        combined = self.result()
        self.assertEqual(set(combined['families']), {'shared'})
        self.assertEqual([path['weight'] for path in combined['paths']], [0.5, 0.25, 0.25])

        # A third model in one of two families splits that family's share by model.
        sibling = deepcopy(self.catalogue[0])
        sibling.update(source='sibling', model='Synthetic sibling')
        self.catalogue.append(sibling)
        self.request['sources'].append('sibling')
        self.assignments['sibling'] = dict(provider='Google', family='shared')
        self.assignments['hrdps']['family'] = 'hrdps'
        expanded = self.result()
        self.assertEqual([path['weight'] for path in expanded['paths']], [0.5] + [0.125] * 4)
        self.assertEqual(expanded['paths'][1]['identity']['trackId'], expanded['paths'][3]['identity']['trackId'])

    def test_summary_only_withholds_paths(self):
        self.catalogue[0]['fields'][0]['statistic'] = 'mean'
        mixed = self.result()
        self.assertEqual(mixed['sources']['wn3']['status'], 'withheld_summary')
        self.assertEqual([path['weight'] for path in mixed['paths']], [1])
        self.catalogue[1]['ready'] = False
        summary_only = self.result()
        self.assertEqual(summary_only['paths'], [])
        self.assertEqual(summary_only['mixture'], {'status': 'withheld_no_paths'})


if __name__ == '__main__':
    unittest.main()
