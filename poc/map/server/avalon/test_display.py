"""UTC dispatcher checks with isolated provider stand-ins."""
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import patch
from poc.map.server.avalon import legacy as server
class Dispatch(unittest.TestCase):
    def test_provider_and_utc_contract(self):
        for model,field,module in [('hr','wind','hr_surface'),('hr','precipitation','hr_precip'),('wn','humidity','wn_humidity'),('wn','precipitation','wn_precip')]:
            fake=types.SimpleNamespace(grid_at=lambda f,v:dict(field=f,valid=v))
            with patch.dict(sys.modules,{'poc.map.server.avalon.'+module:fake}):
                self.assertEqual(server.grid(model,field,'1'),dict(field=field,valid='2026-12-23T01:00:00Z'))
        self.assertIn('why',server.grid_at('hr','wind','2026-12-23T01:00:00'))
