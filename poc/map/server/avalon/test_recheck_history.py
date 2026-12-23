from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import unittest

from poc.map.server.avalon.recheck_history import replay_decision

EXPERIMENTS = Path(__file__).resolve().parents[4] / 'docs' / 'experiments'
FIXTURE = EXPERIMENTS / 'avalon-recheck' / 'histories' / 'simulated.json'


class RecheckHistoryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(FIXTURE.read_text())
        self.records = self.fixture['records']

    def replay(self, step, records=None):
        return replay_decision(self.records if records is None else records,
                               cutoff=self.fixture['cutoffs'][step],
                               **{key: self.fixture[key] for key in ('feeds', 'arrival', 'setup', 'end')})

    def test_parent_completion_changes_only_the_recheck(self):
        early, late = self.replay(0), self.replay(1)
        self.assertEqual(early.history.cutoff, '2027-01-11T00:00:00Z')
        self.assertEqual(late.history.cutoff, '2027-01-11T00:35:00Z')
        self.assertEqual(late.history.display_times()['setup']['iso'], '2027-01-10T22:05:00-03:30')
        initial, update = early.history.support[0], late.history.support[0]
        self.assertEqual(initial.snapshot.snapshot_id, 'cloud-initial')
        self.assertTrue(initial.arrival)
        self.assertTrue(initial.setup)
        self.assertFalse(initial.continuous)
        self.assertEqual(update.snapshot.snapshot_id, 'cloud-revision')
        self.assertEqual(update.snapshot.issued, '2027-01-11T00:10:00Z')
        self.assertEqual(update.snapshot.published, '2027-01-11T00:15:00Z')
        self.assertEqual(update.snapshot.receipt, '2027-01-11T00:25:00Z')
        self.assertEqual(update.snapshot.complete_receipt, '2027-01-11T00:34:00Z')
        self.assertTrue(update.continuous)
        self.assertEqual(early.history, self.replay(0, self.records[:1] + self.records[2:]).history)

        changed = deepcopy(self.records)
        changed[1]['snapshotId'] = 'different-revision'
        changed[1]['cachedTimes'] = []
        self.assertEqual(early.history, self.replay(0, changed).history)
        self.assertEqual(self.replay(1, changed).history.support[0].reasons,
                         ('arrival_unsupported', 'setup_unsupported', 'interval_unsupported', 'missing_cached_coverage'))

    def test_last_parent_one_minute_late_preserves_fallback(self):
        self.records[1]['parentReceipts'][-1] = '2027-01-10T21:06:00-03:30'
        for step in (0, 1):
            replay = self.replay(step)
            self.assertEqual(replay.history.support[0].snapshot.snapshot_id, 'cloud-initial')
            self.assertIn(('cloud-revision', 'late'),
                          {(entry.snapshot_id, entry.reason) for entry in replay.exclusions})

    def test_aurora_instant_and_unavailable_feeds(self):
        replay = self.replay(1)
        _, aurora, expired, missing = replay.history.support
        self.assertEqual(aurora.snapshot.instants, ('2027-01-11T01:30:00Z',))
        self.assertFalse(aurora.arrival)
        self.assertFalse(aurora.setup)
        self.assertFalse(aurora.continuous)
        self.assertIn('validity_ended_before_session', aurora.reasons)
        self.assertEqual(expired.reasons, ('missing_snapshot', 'expired'))
        self.assertEqual(missing.reasons, ('missing_snapshot',))
        exact = replay_decision(self.records, feeds=['aurora'], cutoff=replay.history.cutoff,
                                arrival='2027-01-11T01:30:00Z', setup='2027-01-11T01:30:00Z',
                                end=replay.history.end).history.support[0]
        self.assertTrue(exact.arrival)
        self.assertTrue(exact.setup)
        self.assertFalse(exact.continuous)

    def test_cached_intervals_join_at_boundary_but_cannot_bridge_a_gap(self):
        first, second = self.records[:2]
        t1, t2, t3 = '2027-01-11T01:40:00Z', '2027-01-11T01:41:00Z', '2027-01-11T01:50:00Z'
        second.update(validTimes=[t1, t3], cachedTimes=[t1, t3],
                      intervals={t1: [self.fixture['arrival'], t1], t3: [t1, t3]})
        self.assertTrue(self.replay(1).history.support[0].continuous)
        second['intervals'][t3][0] = t2
        self.assertFalse(self.replay(1).history.support[0].continuous)
        first['intervals'] = {'2027-01-10T22:10:00-03:30': [self.fixture['arrival'], '2027-01-10T22:10:00-03:30']}
        point = replay_decision([first], feeds=['branch-cloud'], cutoff=self.fixture['cutoffs'][0],
                                arrival=self.fixture['arrival'], setup='2027-01-10T22:10:00-03:30',
                                end=self.fixture['end']).history.support[0]
        self.assertTrue(point.arrival)
        self.assertFalse(point.setup)

    def test_snapshot_is_immutable_and_independent_of_input_order(self):
        history = self.replay(1).history
        self.assertEqual(history, self.replay(1, reversed(self.records)).history)
        self.records[1]['parentReceipts'].clear()
        self.assertEqual(len(history.support[0].snapshot.parent_receipts), 2)
        with self.assertRaises(FrozenInstanceError):
            history.support[0].snapshot.snapshot_id = 'overwritten'

    def test_unverified_time_evidence_and_ordering_are_excluded(self):
        revision = self.records[1]
        for key, value, reason in (
            ('parentReceipts', [None], 'missing_receipt'),
            ('issued', None, 'unverified'),
            ('published', '2027-01-10T21:00:00-03:30', 'clock_conflict'),
        ):
            with self.subTest(key=key):
                records = [self.records[0], dict(revision, **{key: value})]
                result = self.replay(1, records)
                self.assertEqual(result.history.support[0].snapshot.snapshot_id, 'cloud-initial')
                self.assertEqual(result.exclusions[0].reason, reason)

    def test_retained_town_trace_does_not_supply_predictive_coverage(self):
        retained = EXPERIMENTS / 'avalon' / 'event-geometry' / 'aurora' / 'retained.json'
        for town, row in json.loads(retained.read_text())['public_towns'].items():
            with self.subTest(town=town):
                forecast = row['forecast']
                edition = forecast['edition']
                target = forecast['valid_start_utc']
                metadata = dict(
                    feed=town, snapshotId=f"{town}:{edition['revision']}", issued=None,
                    initialization=forecast['observed_utc'], observationTime=forecast['observed_utc'],
                    published=edition['release_utc'], receipt=edition['complete_receipt_utc'],
                    parentReceipts=[], expires=edition['expires_utc'],
                    ready=row['forecast_at_setup'], validTimes=[target], cachedTimes=[target],
                )
                result = replay_decision([metadata], feeds=[town], cutoff=row['cutoff_utc'],
                                         arrival=target, setup=target, end='2026-12-22T16:40:00Z')
                self.assertEqual(result.exclusions[0].reason, 'unverified')
                self.assertEqual(result.history.support[0].reasons, ('missing_snapshot', 'unverified'))
                self.assertFalse(result.history.support[0].continuous)


if __name__ == '__main__':
    unittest.main()
