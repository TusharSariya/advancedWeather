import copy
import json
from pathlib import Path
import unittest
from poc.map.server.m3.schema import (validate_record, validate_envelope,
    eligible_for_cutoff, display_date, UNITS, FIELD_STATUS)

ROOT = Path(__file__).resolve().parents[5]

class ContractTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads((ROOT / 'docs/experiments/m3/schema/synthetic.json').read_text())

    def test_round_trip_zero_and_mask(self):
        for masked in (False, True):
            r = copy.deepcopy(self.record)
            r.update(mask=masked, value=None if masked else 0,
                     missingReason='outside coverage' if masked else None)
            self.assertEqual(validate_record(json.loads(json.dumps(r))), r)
            self.assertEqual(display_date(r['validUtc']), '2027-01-09')
            self.assertEqual(r['validUtc'], '2027-01-10T01:30:00Z')

    def test_rejections(self):
        for key, value in [('schemaVersion', 2), ('units', None), ('mask', True),
                           ('value', float('nan')), ('fullReceiptUtc', 'bad')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_record(dict(self.record, **{key: value}))
        site = dict(self.record['site'], id='whitbourne')
        with self.assertRaises(ValueError):
            validate_record(self.record, expected_site=site)

    def test_receipt_cutoff(self):
        self.assertTrue(eligible_for_cutoff(self.record, '2027-01-10T00:00:00Z'))
        self.assertFalse(eligible_for_cutoff(self.record, '2027-01-09T23:00:00Z'))
        self.record['fullReceiptUtc'] = None
        self.assertFalse(eligible_for_cutoff(self.record, '2027-01-10T00:00:00Z'))

    def test_envelope(self):
        identity = dict(scene='synthetic', scenario='baseline', source='synthetic',
            site='st-johns', target='synthetic-target', cutoffUtc='2027-01-10T00:00:00Z',
            validUtc=self.record['validUtc'])
        env = dict(schemaVersion=1, identity=identity, generation=3,
                   frameStatus='ready', records=[self.record])
        self.assertEqual(validate_envelope(env, identity, 3), env)
        with self.assertRaises(ValueError):
            validate_envelope(env, identity, 4)
        self.record['fullReceiptUtc'] = None
        with self.assertRaises(ValueError):
            validate_envelope(env, identity, 3)

    def test_strict_metadata(self):
        for key in ('value', 'missingReason', 'releaseUtc'):
            record = dict(self.record)
            del record[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_record(record)
        for stamp in ('2027-01-10Z', '2027-01-10 01:30:00Z', '2027-01-10T01:30Z'):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                validate_record(dict(self.record, validUtc=stamp))
        unknown_release = dict(self.record, releaseUtc=None)
        self.assertTrue(eligible_for_cutoff(unknown_release, '2027-01-10T00:00:00Z'))
        self.assertIsNone(validate_record(unknown_release)['releaseUtc'])

    def test_nonready_and_version(self):
        identity = dict(scene='synthetic', scenario='baseline', source='synthetic',
            site='st-johns', target='synthetic-target', cutoffUtc='2027-01-10T00:00:00Z',
            validUtc=self.record['validUtc'])
        env = dict(schemaVersion=1, identity=identity, generation=3,
                   frameStatus='ready', records=[self.record])
        for version in (True, 1.0):
            with self.subTest(version=version), self.assertRaises(ValueError):
                validate_envelope(dict(env, schemaVersion=version), identity, 3)
        for status in ('missing', 'quarantined'):
            with self.subTest(status=status), self.assertRaises(ValueError):
                validate_envelope(dict(env, frameStatus=status), identity, 3)
            validate_envelope(dict(env, frameStatus=status, records=[]), identity, 3)

    def test_all_fields(self):
        self.assertEqual(len(UNITS), 16)
        for field, units in UNITS.items():
            r = dict(self.record, field=field, units=units)
            self.assertEqual(validate_record(r)['field'], field)
            self.assertEqual(FIELD_STATUS[field], 'supported')

if __name__ == '__main__':
    unittest.main()
