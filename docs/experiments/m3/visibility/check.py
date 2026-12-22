"""Offline #374 policy experiment; synthetic values are not observations."""
import json
import math
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[4]
REASON = 'level conflict; cap and diagnostic interpretation unresolved'


def reading(field, value, unit, receipt, cutoff, threshold=None):
    result = dict(field=field, raw=value, native_unit=unit, value=None,
                  status='withheld', reason=None)
    if field in ('VISLFG', 'VISIFG'):
        result['reason'] = REASON
    elif threshold is not None:
        result['reason'] = 'no documented threshold policy'
    elif receipt is None or datetime.fromisoformat(receipt) > datetime.fromisoformat(cutoff):
        result['reason'] = 'complete receipt unavailable at cutoff'
    elif value is None:
        result['reason'] = 'missing value'
    elif type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        result['reason'] = 'invalid value'
    elif field == 'synthetic_general_visibility' and unit == 'm':
        result.update(value=value / 1000, unit='km', status='eligible')
    elif field == 'TCDC' and unit == '%' and value <= 100:
        result.update(value=value, unit='%', status='eligible')
    else:
        result['reason'] = 'unqualified field or unit; no fog flag mapping'
    return result


class Checks(unittest.TestCase):
    receipt = '2026-12-22T00:30:00Z'
    cutoff = '2026-12-22T01:00:00Z'

    def read(self, field, value, unit, **kwargs):
        return reading(field, value, unit, self.receipt, self.cutoff, **kwargs)

    def test_general_visibility(self):
        r = self.read('synthetic_general_visibility', 2500, 'm')
        self.assertEqual(f"{r['value']:g} {r['unit']}", '2.5 km')
        self.assertEqual(self.read('synthetic_general_visibility', 0, 'm')['value'], 0)

    def test_retained_fog_excluded_cloud_independent(self):
        rows = json.loads((ROOT / 'docs/experiments/22-hrdps-fields/extract.json').read_text())
        for row in rows:
            for cell in row['cells']:
                field = row['field']
                r = reading(field, cell['value'], '%' if field == 'TCDC' else 'm',
                            row['received_utc'], '2026-12-21T19:00:00Z')
                self.assertEqual(r['field'], field)
                if field == 'TCDC':
                    self.assertEqual(r['value'], 100)
                else:
                    self.assertEqual(cell['value'], 10000)
                    self.assertIsNone(r['value'])
                    self.assertEqual(r['reason'], REASON)
                    self.assertEqual(row['metadata']['typeOfFirstFixedSurface'], 'sfc')
                    self.assertEqual(row['metadata']['scaledValueOfFirstFixedSurface'], 2)

    def test_binary_and_name_threshold_rejected(self):
        for field in ('VISLFG', 'VISIFG', 'fog', 'VIS_name_guessed'):
            self.assertEqual(self.read(field, 10000, 'm', threshold=1000)['status'], 'withheld')
        self.assertEqual(self.read('fog', 0, 'flag')['status'], 'withheld')

    def test_missing_bad_unit_and_nonfinite(self):
        for value in (None, -1, float('nan'), float('inf'), True):
            self.assertIsNone(self.read('synthetic_general_visibility', value, 'm')['value'])
        self.assertIsNone(self.read('synthetic_general_visibility', 2500, 'km')['value'])

    def test_cutoff_and_local_date(self):
        for receipt in (None, '2026-12-22T01:00:01Z'):
            self.assertIsNone(reading('synthetic_general_visibility', 2500, 'm', receipt, self.cutoff)['value'])
        valid = datetime.fromisoformat('2026-12-22T01:00:00Z')
        self.assertEqual(str(valid.astimezone(ZoneInfo('America/St_Johns')).date()), '2026-12-21')


if __name__ == '__main__':
    unittest.main(verbosity=2)
