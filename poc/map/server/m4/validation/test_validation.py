import contextlib
import io
import unittest
from unittest.mock import patch
from m4.validation import Store, InvalidRecord

T = '2026-12-23T01:00:00Z'  # December 22 21:30 NST
NOW = '2026-12-23T02:00:00Z'


def record(**overrides):
    return dict(dict(synthetic=True, consent=True, id=1, subject=1, event=1,
                     site='COAST-A', kind='camera', valid=T, receipt=T,
                     expires='2026-12-24T00:00:00Z', clock_error=0.5,
                     health='ok', outcome='success', configuration='synthetic-fixed-1'), **overrides)


class ValidationTests(unittest.TestCase):
    def test_pair_and_independent_outcomes(self):
        s = Store()
        s.put(record())
        self.assertEqual(s.view(T, NOW)['outcomes']['camera']['INLAND-B'], 'unknown')
        s.put(record(id=2, subject=2, site='INLAND-B'))
        v = s.view(T, NOW)
        self.assertEqual((v['paired_slots'], v['events']), (1, 1))
        self.assertEqual(v['outcomes']['visual']['COAST-A'], 'unknown')
        self.assertEqual(v['forecast_skill'], 'unmeasured')

    def test_late_and_expired(self):
        s = Store()
        s.put(record(receipt=NOW))
        self.assertEqual(s.view(T, NOW)['records'], 0)
        self.assertEqual(s.view(NOW, NOW)['records'], 1)
        self.assertEqual(s.view(NOW, '2026-12-24T00:00:00Z')['records'], 0)

    def test_withdraw_delete_reimport(self):
        s = Store()
        s.put(record())
        s.withdraw(1)
        self.assertEqual(s.view(T, NOW)['records'], 0)
        with self.assertRaises(InvalidRecord):
            s.put(record())
        s.put(record(id=2, subject=2))
        s.delete(2)
        self.assertEqual(s.view(T, NOW)['records'], 0)

    def test_quality_and_event_boundaries(self):
        for overrides in ({'clock_error': None}, {'clock_error': 3}, {'health': 'stale'}, {'health': 'dew'}, {'event': 2}):
            s = Store()
            s.put(record())
            s.put(record(id=2, subject=2, site='INLAND-B', **overrides))
            self.assertEqual(s.view(T, NOW)['paired_slots'], 0)

    def test_leak_rejection_all_fields_and_no_io(self):
        marker = 'SEEDED_PRIVATE_MARKER'
        s = Store()
        output = io.StringIO()
        with patch('socket.socket', side_effect=AssertionError('network forbidden')), contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            for field in record():
                with self.assertRaises(InvalidRecord) as caught:
                    s.put(record(**{field: marker}))
                self.assertNotIn(marker, str(caught.exception))
            with self.assertRaises(InvalidRecord):
                s.put(record(url='https://invalid/' + marker))
            self.assertTrue(s.put(record()))
            self.assertFalse(s.put(record()))
            first = s.export(T, NOW)
            self.assertEqual(first, s.export(T, NOW))
        self.assertNotIn(marker, first + output.getvalue())
        self.assertNotIn('url', first)

    def test_malformed(self):
        for overrides in ({'consent': False}, {'synthetic': False}, {'valid': 'bad'}, {'clock_error': float('nan')}, {'expires': T}):
            with self.assertRaises(InvalidRecord):
                Store().put(record(**overrides))


if __name__ == '__main__':
    unittest.main()

class PersistenceTests(unittest.TestCase):
    def test_restart_permissions_withdrawal_expiry(self):
        import tempfile
        from pathlib import Path
        from m4.validation import PersistentStore
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fictional.sqlite'
            s = PersistentStore(path)
            s.put(record())
            s.close()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            s = PersistentStore(path)
            self.assertEqual(s.view(T, NOW)['records'], 1)
            s.withdraw(1)
            s.close()
            s = PersistentStore(path)
            with self.assertRaises(InvalidRecord):
                s.put(record())
            s.put(record(id=2, subject=2))
            s.delete(2)
            s.close()
            s = PersistentStore(path)
            self.assertEqual(s.view(T, NOW)['records'], 0)
            s.put(record(id=3, subject=3))
            s.view(NOW, '2026-12-25T00:00:00Z')
            s.close()
            s = PersistentStore(path)
            self.assertEqual(s.view(T, NOW)['records'], 0)
            s.close()

    def test_cli_opt_in(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fictional.sqlite'
            run = subprocess.run([sys.executable, '-B', '-m', 'm4.validation', '--store', str(path), 'seed'], capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertFalse(path.exists())
            run = subprocess.run([sys.executable, '-B', '-m', 'm4.validation', '--store', str(path), '--opt-in-fictional', 'seed'], capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn(b'"paired_slots": 1', run.stdout)
