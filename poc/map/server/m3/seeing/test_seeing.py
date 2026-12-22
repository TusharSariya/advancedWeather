import json
from pathlib import Path
import unittest
from . import qualify

FIXTURE = Path(__file__).resolve().parents[5] / 'docs/experiments/m3/seeing/fixture.json'

class SeeingTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(FIXTURE.read_text())

    def run_record(self, record, method='telescope', target=None):
        return qualify(record, self.data['cutoff'], target or self.data['validAt'], method)

    def test_independent_expiry_and_units(self):
        transparency, seeing = map(self.run_record, self.data['records'])
        self.assertEqual(transparency['indicator'], dict(value=.8, units='index 0–1'))
        self.assertEqual(seeing['coverage'], 'expired')
        self.assertIsNone(seeing['indicator'])
        self.assertEqual(seeing['record']['units'], 'arcsec')
        self.assertIn('Telescope', seeing['explanation'])
        self.assertEqual(transparency['localTime'], '2027-01-09T22:00:00-03:30')

    def test_suppression(self):
        for patch in [dict(level='surface'),dict(units=None),dict(cadenceVerified=False),
                      dict(source='ECCC',synthetic=False),dict(field='cloud_total'),
                      dict(completeReceiptUtc=None),dict(completeReceiptUtc='2027-01-10T01:01:00Z'),
                      dict(issueUtc='2027-01-10T00:01:00Z'),dict(value=float('nan'))]:
            with self.subTest(patch=patch):
                result = self.run_record(dict(self.data['records'][0], **patch))
                self.assertIsNone(result['indicator'])
                self.assertTrue(result['reasons'])
                self.assertIsNone(result['successProbability'])

    def test_boundaries_and_methods(self):
        record = self.data['records'][1]
        self.assertEqual(self.run_record(record,target=record['validFromUtc'])['indicator']['value'],1.4)
        self.assertEqual(self.run_record(record,target=record['validUntilUtc'])['coverage'],'expired')
        self.assertIsNone(self.run_record(record,'camera',record['validFromUtc'])['indicator'])
        self.assertIsNone(self.run_record(record,target='2027-01-10T00:29:59Z')['indicator'])

    def test_no_mutation(self):
        record = self.data['records'][0]
        result = self.run_record(record)
        result['record']['methods'].clear()
        self.assertEqual(len(record['methods']),3)
