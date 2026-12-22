import unittest
from .plan import Read, plan


class PlanTests(unittest.TestCase):
    def test_shared_site_chunk_and_prior_discovery(self):
        r = Read('field/c/0', '1', 100, 10, 19, 'both sites')
        result = plan([r, r], requests_used=8, bytes_used=1000)
        self.assertEqual((result['requests'], result['bytes']), (9, 1010))
        self.assertEqual(result['reads'], (r,))

    def test_bounds_and_mixed_revision(self):
        a = Read('field', '1', 100, 0, 9, 'chunk')
        with self.assertRaises(ValueError):
            plan([a, Read('field', '2', 100, 10, 19, 'chunk')])
        for bad in [Read('field', '1', 100, 0, 100, 'chunk'),
                    Read('field', '', 100, 0, 9, 'chunk'),
                    Read('field', '1', 100, True, 9, 'chunk')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                plan([bad])
        with self.assertRaises(ValueError):
            plan([a], requests_used=32)
        with self.assertRaises(ValueError):
            plan([a], bytes_used=256*1024**2)

    def test_distinct_fields_are_not_deduplicated(self):
        reads = [Read(str(i), '1', 100, 0, 9, 'field') for i in range(8)]
        self.assertEqual(plan(reads)['requests'], 8)
        self.assertEqual(plan(reads)['bytes'], 80)


if __name__ == '__main__':
    unittest.main()
