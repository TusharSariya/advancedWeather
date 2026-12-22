import unittest
import tempfile
from pathlib import Path
from m3.capture import dry_manifest, capture, DOCS, URLS
class CaptureTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="m3-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
    def test_dry(self):
        plan = dry_manifest()
        self.assertEqual(plan['requests'], 6)
        self.assertEqual(len(set(URLS)), 4)
        self.assertFalse(plan['live'])
    def test_cache_never_fetches(self):
        class Cached:
            def get_or_create(self, identity, factory): return 'cached'
        def forbidden(*args): raise AssertionError('network')
        self.assertEqual(capture(Cached(), forbidden, {}), 'cached')
    def test_unknown_terms_stop(self):
        class Empty:
            root = self.root
            def get_or_create(self, identity, factory): return factory()
        def forbidden(*args): raise AssertionError('network')
        with self.assertRaises(ValueError): capture(Empty(), forbidden, {})
    def test_changed_terms_stop_after_first_request(self):
        from m3.budget import FakeTransport
        class Empty:
            root = self.root
            def get_or_create(self, identity, factory): return factory()
        transport = FakeTransport([(200,[b'changed'])])
        with self.assertRaises(ValueError):
            capture(Empty(), transport, dict.fromkeys(DOCS, '0'*64))
        self.assertEqual(transport.calls, 1)
    def test_rejected_terms_stop_before_data(self):
        from m3.budget import FakeTransport
        class Empty:
            root = self.root
            def get_or_create(self, identity, factory): return factory()
        transport = FakeTransport([(200,[b'terms']), (200,[b'policy'])])
        with self.assertRaises(ValueError):
            capture(Empty(), transport, review_terms=lambda files: False)
        self.assertEqual(transport.calls, 2)
    def test_invalid_payload_stops_without_retry(self):
        from m3.budget import FakeTransport
        class Empty:
            root = self.root
            def get_or_create(self, identity, factory): return factory()
        transport = FakeTransport([(200,[b'terms']), (200,[b'policy']), (200,[b'not grib'])])
        with self.assertRaises(ValueError):
            capture(Empty(), transport, review_terms=lambda files: True)
        self.assertEqual(transport.calls, 3)
    def test_missing_file_stops_without_retry(self):
        from m3.budget import FakeTransport, BudgetError
        class Empty:
            root = self.root
            def get_or_create(self, identity, factory): return factory()
        transport = FakeTransport([(200,[b'terms']), (200,[b'policy']), (404,[b'missing'])])
        with self.assertRaises(BudgetError):
            capture(Empty(), transport, review_terms=lambda files: True)
        self.assertEqual(transport.calls, 3)
