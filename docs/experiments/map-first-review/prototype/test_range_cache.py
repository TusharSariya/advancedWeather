import unittest
from unittest.mock import patch
import range_cache
class Range(unittest.TestCase):
 def test_invalid(self):
  self.assertIn('why',range_cache.grid_at('hr','wind','2026-12-23T01:00:00'))
 def test_native_precedence(self):
  with patch('wn_precip.grid_at',return_value={'source':'current'}) as read:
   self.assertEqual(range_cache.grid_at('wn','precipitation','2026-12-23T01:00:00Z'),{'source':'current'})
 def test_outside(self):
  self.assertIn('why',range_cache.grid_at('wn','cloud','2050-01-01T00:00:00Z'))
