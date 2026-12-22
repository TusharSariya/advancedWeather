import importlib.util
import unittest
from pathlib import Path
from trajectory import position, sample, method_window

ROOT = Path(__file__).resolve().parents[5]

class Tests(unittest.TestCase):
    def test_reference(self):
        spec = importlib.util.spec_from_file_location('reference', ROOT/'docs/experiments/18-jupiter-track/proof.py')
        ref = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ref)
        ref.main()

    def test_dates_sites_and_midnight(self):
        a = position('stjohns', '2026-12-23T03:30:00Z')
        b = position('whitbourne', a['utc'])
        self.assertIn('T00:00:00-03:30', a['local'])
        self.assertEqual(a, position('stjohns', a['local']))
        self.assertNotEqual(a['azimuth_deg'], b['azimuth_deg'])
        self.assertNotEqual(a['azimuth_deg'], position('stjohns','2027-01-10T03:30:00Z')['azimuth_deg'])

    def test_missing(self):
        a = position('stjohns', '2026-12-23T03:30:00Z')
        for result in (position('stjohns','2025-12-23T00:00:00Z'), sample([a], 'whitbourne', a['utc']), sample([], 'stjohns', a['utc']), sample([a], 'stjohns', '2026-12-23T04:00:00Z')):
            self.assertEqual(result['status'], 'unavailable')
        with self.assertRaises(ValueError):
            position('stjohns','2026-12-23T00:00:00')

    def test_methods(self):
        self.assertEqual(method_window('visual',True,False)['status'],'pass')
        self.assertEqual(method_window('telescope',True,False)['status'],'fail')
        self.assertEqual(method_window('camera',True,None)['status'],'unknown')

if __name__ == '__main__':
    unittest.main()
