"""Offline integration of #16 selection and #17 coverage; synthetic decisions."""
import copy
import csv
import importlib.util
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = ROOT / 'docs/experiments'
spec = importlib.util.spec_from_file_location('snapshot', SOURCE / '16-snapshot-time/proof.py')
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)
EARLY = '2027-01-10T00:00:00Z'
LATER = '2027-01-10T00:10:00Z'


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def evidence(value, qc=True):
    if value is None or not qc:
        return {'proxy': 'unknown', 'trip_outcome': 'unknown', 'reason': 'missing_or_unusable_proxy'}
    # Deliberately synthetic test threshold, not a scientific label policy.
    return {'proxy': 'failed' if value < 1 else 'passed', 'trip_outcome': 'unknown',
            'reason': 'synthetic_horizontal_visibility_threshold_1_km'}


def build():
    a, b, o = json.loads((SOURCE / '16-snapshot-time/examples.json').read_text())
    frozen = copy.deepcopy([a])
    before = snapshot.select(frozen, EARLY)
    appended = [a, b, o]
    after = snapshot.select(frozen, EARLY)
    with (SOURCE / '17-visibility-audit/comparison.csv').open() as stream:
        coverage = list(csv.DictReader(stream))
    return {
        'evidence_mode': 'synthetic integration; retained measured coverage only',
        'policy': '16-proposed-single-slot; synthetic-proxy-1km',
        'manifest': {'id': 'synthetic-departure-1', 'record_ids': ['A'], 'cutoff_utc': EARLY,
                     'display_local': '2027-01-09T20:30:00-03:30', 'zone': 'America/St_Johns'},
        'before_correction': before, 'same_decision_after_correction_and_outcome': after,
        'historical_known_receipt_scan': snapshot.select(appended, EARLY),
        'new_decision_after_correction': snapshot.select(appended, LATER),
        'later_selection': snapshot.select(appended, '2027-01-10T03:00:00Z'),
        'outcome_attachment': {'decision': 'synthetic-departure-1', 'observation_id': 'O',
                               'valid_utc': o['valid_at'], 'received_utc': o['received']['utc'],
                               'role': 'evaluation_only', 'proxy': evidence(0.5)},
        'missing_proxy': evidence(None), 'bad_quality_proxy': evidence(0.5, False),
        'insufficient_receipt': snapshot.select([dict(a, id='U', received={'state': 'unknown'})], EARLY),
        'coverage': {'stations': len(coverage), 'qc_hours': sum(int(r['fresh_qc_usable']) for r in coverage),
                     'stations_without_visibility': sum(int(r['fresh_qc_usable']) == 0 for r in coverage),
                     'role': 'retrospective coverage; not departure inputs or trip outcomes'},
        'handoff_23': 'retain missing proxy and candidate station coverage; threshold/instrument review pending',
        'handoff_35': {'eligible_calibration_trip_labels': 0, 'calibrated_percentage': None},
    }


class Integration(unittest.TestCase):
    def test_expected_trace(self):
        self.assertEqual(build(), json.loads((HERE / 'trace.json').read_text()))

    def test_frozen_decision_bytes_and_expected_versions(self):
        t = build()
        self.assertEqual(encode(t['before_correction']), encode(t['same_decision_after_correction_and_outcome']))
        self.assertEqual(t['before_correction'], {'selected': 'A', 'excluded': {}})
        self.assertEqual(t['historical_known_receipt_scan'], t['before_correction'])
        self.assertEqual(t['new_decision_after_correction'], {'selected': 'B', 'excluded': {'A': 'superseded'}})
        self.assertEqual(t['later_selection'], {'selected': 'B', 'excluded': {'A': 'superseded', 'O': 'outcome_only'}})

    def test_unknown_later_metadata_requires_frozen_manifest(self):
        a = json.loads((SOURCE / '16-snapshot-time/examples.json').read_text())[0]
        saved = copy.deepcopy([a])
        unknown = dict(a, id='later-unknown', received={'state': 'unknown'})
        historical = snapshot.select(saved, EARLY)
        self.assertNotEqual(snapshot.select([a, unknown], EARLY), historical)
        self.assertEqual(snapshot.select(saved, EARLY), historical)
        self.assertIsNone(build()['insufficient_receipt']['selected'])

    def test_proxy_is_not_trip_failure_or_calibration(self):
        t = build()
        self.assertEqual(t['missing_proxy']['proxy'], 'unknown')
        self.assertEqual(t['bad_quality_proxy']['proxy'], 'unknown')
        self.assertEqual(t['outcome_attachment']['proxy']['proxy'], 'failed')
        self.assertEqual(t['outcome_attachment']['proxy']['trip_outcome'], 'unknown')
        self.assertEqual(t['coverage']['qc_hours'], 1437)
        self.assertEqual(t['coverage']['stations'], 13)
        self.assertEqual(t['coverage']['stations_without_visibility'], 11)
        self.assertEqual(t['handoff_35']['eligible_calibration_trip_labels'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
