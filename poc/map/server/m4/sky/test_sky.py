import unittest
from m4.sky import sample, bundled

class SkyTest(unittest.TestCase):
    def test_static_reuse_and_no_initialization(self):
        bundled.cache_clear()
        a = sample('st-johns', '2027-01-10T00:00:00Z')
        b = sample('st-johns', '2027-01-10T00:00:00Z')
        self.assertFalse(a['cacheHit'])
        self.assertTrue(b['cacheHit'])
        self.assertEqual(a['contentSHA256'], b['contentSHA256'])
        self.assertIsNone(a['initializationUTC'])
        self.assertAlmostEqual(a['record']['azimuthDeg'], 79.284264452)

    def test_no_stale_element_or_missing_time_fallback(self):
        for target in ['satellite', 'sun', 'moon']:
            self.assertIsNone(sample('st-johns', '2027-01-10T00:00:00Z', target)['record'])
        self.assertIsNone(sample('whitbourne', '2026-12-23T01:00:00Z')['record'])
        with self.assertRaises(ValueError):
            sample('st-johns', 'invalid')

if __name__ == '__main__':
    unittest.main()

class RetainedFailureTest(unittest.TestCase):
    def test_missing_malformed_and_rights_errors(self):
        from unittest.mock import patch
        from m4.cache import CacheError
        import sqlite3
        for error in [sqlite3.OperationalError('missing table'),CacheError('rights'),ValueError('invalid timestamp'),TypeError('malformed'),KeyError('source')]:
            with patch('m4.sky.retained.sample',side_effect=error):
                self.assertIsNone(sample('st-johns','2026-12-23T01:00:00Z','moon')['record'])
