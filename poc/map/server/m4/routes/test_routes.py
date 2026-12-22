import unittest
from m4.routes import compare

class Routes(unittest.TestCase):
    def test_gate_and_deadline(self):
        rows = compare('gate')['rows']
        self.assertEqual([r['status'] for r in rows], ['eligible', 'ineligible', 'ineligible'])
        self.assertEqual(len({r['deadline'] for r in rows}), 1)
        self.assertTrue(all(r['status'] == 'ineligible' for r in compare('fixture', 0)['rows']))
    def test_unknown_inputs(self):
        for case in ('missing', 'stale', 'malformed'):
            self.assertTrue(all(r['status'] == 'unknown' for r in compare(case)['rows']))
        with self.assertRaises(ValueError): compare('other')
    def test_repeat(self):
        self.assertEqual(compare(), compare())
