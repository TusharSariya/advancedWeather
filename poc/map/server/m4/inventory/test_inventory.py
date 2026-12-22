import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from m4.inventory import build_registry, load_registry

ROOT = Path(__file__).resolve().parents[5]

class InventoryTests(unittest.TestCase):
    def test_complete_offline_cache(self):
        with patch('socket.socket', side_effect=AssertionError('network forbidden')):
            result = build_registry(ROOT)
            self.assertEqual(len(result['sources']), 54)
            self.assertEqual(sum(r['disposition'] == 'retained_report_only' for r in result['sources']), 1)
            self.assertFalse(any(r['quality']['live_feed_verified'] for r in result['sources']))
            self.assertEqual(result, load_registry(ROOT / 'docs/experiments/m4/inventory/registry.json', ROOT))
            self.assertEqual(result['sources'][0]['product_id'], result['sources'][1]['product_id'])
    def test_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                build_registry(directory)
    def test_stale_and_malformed(self):
        result = build_registry(ROOT)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'cache.json'
            result['sources'][2]['quality']['live_feed_verified'] = True
            path.write_text(json.dumps(result))
            with self.assertRaises(ValueError):
                load_registry(path, ROOT)
            path.write_text('{')
            with self.assertRaises(ValueError):
                load_registry(path, ROOT)
    def test_duplicate_routes(self):
        from m4.inventory import read_csv
        def altered(path):
            rows = read_csv(path)
            return rows + [copy.deepcopy(rows[0])] if path.name == 'routes.csv' else rows
        with patch('m4.inventory.read_csv', side_effect=altered):
            with self.assertRaisesRegex(ValueError, 'duplicate routes'):
                build_registry(ROOT)
    def test_reference_values(self):
        values = json.loads((ROOT / 'docs/experiments/m3/demo/comparisons.json').read_text())
        target = {r['site']: r['value'] for r in values if r['validUtc'] == '2026-12-23T01:00:00Z'}
        self.assertAlmostEqual(target['stjohns'], 98.975)
        self.assertAlmostEqual(target['whitbourne'], 82.775)
