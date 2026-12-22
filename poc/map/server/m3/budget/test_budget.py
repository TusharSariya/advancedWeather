import unittest
from poc.map.server.m3.budget import Budget, BudgetError, Route, FakeTransport

URL = 'https://synthetic.invalid/data/a'
ROUTE = Route('synthetic.invalid', '/data/', True, 'free', 'synthetic evidence')

class Tests(unittest.TestCase):
    def test_exact_limit_four_objects_and_retries(self):
        b = Budget([ROUTE], clock=lambda: 0)
        # Four manifest objects, each with two failed attempts and one success.
        transport = FakeTransport([(s, [bytes(2796202 + (i < 8))])
                                   for i, s in enumerate([503, 503, 200] * 4)])
        for obj in 'abcd':
            for attempt in range(3):
                if attempt < 2:
                    with self.assertRaises(BudgetError):
                        b.fetch(URL[:-1]+obj, transport, purpose='synthetic retry')
                else:
                    b.fetch(URL[:-1]+obj, transport)
        self.assertEqual((b.reserved, b.consumed, b.bytes), (12, 12, 33554432))
        with self.assertRaises(BudgetError):
            b.fetch(URL, transport)
        self.assertEqual(transport.calls, 12)

    def test_byte_over_discards_and_stops(self):
        b = Budget([ROUTE], bytes_limit=3)
        t = FakeTransport([(200, [b'abc', b'd'])])
        with self.assertRaises(BudgetError):
            b.fetch(URL, t)
        self.assertEqual((b.bytes, t.closed), (4, 1))
        with self.assertRaises(BudgetError):
            b.fetch(URL, t)
        self.assertEqual(t.calls, 1)

    def test_denied_zero_calls(self):
        for route in [Route('synthetic.invalid', '/'),
                      Route('synthetic.invalid', '/', True, 'billable', 'evidence'),
                      Route('synthetic.invalid', '/', True, 'unknown', 'evidence'),
                      Route('other.invalid', '/', True, 'free', 'evidence')]:
            b, t = Budget([route]), FakeTransport([])
            with self.assertRaises(BudgetError):
                b.fetch(URL, t)
            self.assertEqual((b.reserved, t.calls), (0, 0))

    def test_local_hit_bypasses_producer(self):
        b, t = Budget([ROUTE]), FakeTransport([])
        cache = {URL: b'local'}
        def get():
            return cache[URL] if URL in cache else b.fetch(URL, t)
        self.assertEqual(get(), b'local')
        self.assertEqual((b.reserved, t.calls), (0, 0))

    def test_time_and_redirect(self):
        now = [0]
        b = Budget([ROUTE], clock=lambda: now[0])
        def slow(url, deadline):
            now[0] = 181
            return 200, iter([b'a']), lambda: None
        with self.assertRaises(BudgetError):
            b.fetch(URL, slow)
        self.assertEqual(b.events[0]['elapsed_seconds'], 181)
        b, t = Budget([ROUTE]), FakeTransport([(302, [])])
        with self.assertRaises(BudgetError):
            b.fetch(URL, t)
        self.assertEqual((t.calls, t.closed), (1, 1))

if __name__ == '__main__':
    unittest.main()
