import json
import unittest
from pathlib import Path

from avalon.scenario_inputs import build_manifest

FIXTURES = (Path(__file__).resolve().parents[4] /
            'docs/experiments/avalon/weather-scenarios/inputs')


class ScenarioInputsTest(unittest.TestCase):
    def setUp(self):
        fixture = json.loads((FIXTURES / 'synthetic-catalogue.json').read_text())
        self.request = fixture['request']
        self.catalogue = fixture['catalogue']
        self.runs = {run['revision']: run for run in self.catalogue}

    def build(self):
        return build_manifest(self.catalogue, **self.request)

    def test_versioned_manifest_replays_byte_for_byte(self):
        expected = (FIXTURES / 'synthetic-manifest.json').read_text()
        self.assertEqual(json.dumps(self.build(), indent=2) + '\n', expected)
        self.catalogue.reverse()
        self.assertEqual(json.dumps(self.build(), indent=2) + '\n', expected)

    def test_run_selection_preserves_hole_and_native_positions(self):
        manifest = self.build()
        weather_next, hrdps = manifest['sources']
        self.assertEqual(hrdps['run']['revision'], 'hr-pinned')
        self.assertEqual(hrdps['run']['completeReceipt'], self.request['cutoff'])
        for left, right in zip(weather_next['series'], hrdps['series']):
            self.assertEqual(left['point'], right['point'])
            for key in ('gridVersion', 'cellId', 'center'):
                self.assertNotEqual(left['position'][key], right['position'][key])
            self.assertEqual(right['slots'][0]['tracks']['deterministic']['value'],
                             right['slots'][0]['tracks']['deterministic']['nativeValue'] / 100)
            self.assertEqual([slot['status'] for slot in right['slots']],
                             ['present', 'missing_step', 'present'])
        self.assertEqual(manifest['window'][0]['local']['iso'], '2027-01-09T21:30:00-03:30')
        self.assertEqual(weather_next['series'][1]['slots'][2]['tracks']['1'],
                         dict(status='masked_cell', value=None, mask='synthetic_bitmap_zero'))

    def test_late_revision_enters_only_at_its_complete_receipt(self):
        self.assertEqual(self.build()['sources'][1]['run']['revision'], 'hr-pinned')
        self.request['cutoff'] = '2027-01-10T00:00:01Z'
        hrdps = self.build()['sources'][1]
        self.assertEqual(hrdps['run']['revision'], 'hr-late')
        self.assertEqual([slot['status'] for slot in hrdps['series'][0]['slots']],
                         ['missing_step', 'present', 'missing_step'])

    def test_never_fills_a_field_from_another_run_or_layer(self):
        latest = self.runs['wn-total']['fields'][0]
        for key, replacement in [('layer', 'low'), ('units', 'proportion'),
                                 ('cadenceSeconds', 10800), ('timeSupport', 'interval')]:
            with self.subTest(key=key):
                previous = latest[key]
                latest[key] = replacement
                source = self.build()['sources'][0]
                self.assertEqual(source['run']['revision'], 'wn-total')
                self.assertEqual(source['status'], 'incompatible_field')
                latest[key] = previous

    def test_limit_eligibility_by_release_receipt_and_expiry(self):
        revision = self.runs['hr-pinned']
        parent = revision['parents'][0]
        for record, key, value in [
            (revision, 'published', '2027-01-10T00:00:01Z'),
            (revision, 'receiptVerified', False),
            (parent, 'receiptVerified', False),
            (parent, 'expires', self.request['now']),
        ]:
            with self.subTest(key=key, record=record):
                previous = record[key]
                record[key] = value
                self.assertEqual(self.build()['sources'][1]['run']['revision'], 'hr-older')
                record[key] = previous
        self.runs['hr-older']['receiptVerified'] = False
        revision['receiptVerified'] = False
        self.assertEqual(self.build()['sources'][1]['status'], 'no_eligible_run')

    def test_distinguishes_an_incompatible_interval_and_missing_track(self):
        field = self.runs['wn-total']['fields'][0]
        field['steps'][0]['interval'][0] = '2027-01-10T00:45:00Z'
        del field['steps'][1]['samples']['stjohns']['0']
        slots = self.build()['sources'][0]['series'][0]['slots']
        self.assertEqual(slots[0]['status'], 'incompatible_interval')
        self.assertEqual(slots[0]['nativeInterval'][0], '2027-01-10T00:45:00Z')
        self.assertEqual(slots[1]['tracks']['0']['status'], 'missing_sample')
        self.assertEqual(slots[1]['tracks']['1']['status'], 'value')

    def test_grid_mismatch_withholds_samples(self):
        self.runs['hr-pinned']['fields'][0]['locations']['stjohns']['gridVersion'] = 'other'
        series = self.build()['sources'][1]['series'][0]
        self.assertEqual(series['position'], dict(status='identity_mismatch'))
        self.assertTrue(all(slot['status'] == 'identity_mismatch' for slot in series['slots']))

    def test_ambiguous_revision_rank_is_rejected_in_either_order(self):
        tied = dict(self.runs['hr-older'], revision='tied')
        self.catalogue.append(tied)
        for reverse in (False, True):
            with self.subTest(reverse=reverse), self.assertRaisesRegex(ValueError, 'Ambiguous'):
                self.catalogue.reverse()
                self.build()


if __name__ == '__main__':
    unittest.main()
