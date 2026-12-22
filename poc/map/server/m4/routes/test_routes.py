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

    def test_selected_date(self):
        winter=compare(decision='2026-12-23T01:00:00Z')
        summer=compare(decision='2027-06-01T12:00:00Z')
        self.assertFalse(winter['reference']['withinListedSeason'])
        self.assertTrue(summer['reference']['withinListedSeason'])
        self.assertTrue(all(r['status']=='unknown' for r in summer['rows']))
        self.assertEqual(summer['rows'][0]['departure'],'2027-06-01T12:00:00+00:00')
        with self.assertRaises(ValueError):compare(decision='2027-06-01T12:00:00')
