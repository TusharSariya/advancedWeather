import json
import tempfile
import unittest
from pathlib import Path
from extensions.replay import load_replay, TRACE


class ReplayTests(unittest.TestCase):
    def test_retained(self):
        value = load_replay()
        self.assertEqual(value['retained'], json.loads(TRACE.read_text()))
        self.assertEqual([o['usable_minutes'] for o in value['retained']['trace']['options']], [20, 20, 5])
        self.assertEqual(value['success_rule']['continuous_minutes'], 10)

    def test_rejected(self):
        for args in [{'scene': 'newfoundland-evening'}, {'version': 2}, {'path': Path('/absent-trace')}]:
            with self.assertRaises((ValueError, OSError)):
                load_replay(**args)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'empty.json'
            path.write_text('{}')
            with self.assertRaises(ValueError):
                load_replay(path=path)
