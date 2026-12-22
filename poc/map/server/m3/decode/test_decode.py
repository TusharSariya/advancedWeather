import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
import eccodes as ec
from m3.decode import decode_file, validate_metadata, normalize_values

ROOT = Path(__file__).resolve().parents[5]
ISSUE = datetime(2026, 12, 21, tzinfo=timezone.utc)
VALID = datetime(2026, 12, 21, 1, tzinfo=timezone.utc)

class DecodeTests(unittest.TestCase):
    def test_retained_historical(self):
        row = json.loads((ROOT / 'docs/experiments/22-hrdps-fields/extract.json').read_text())[0]
        validate_metadata(row['metadata'], ISSUE, VALID)
        self.assertEqual([c['value'] for c in row['cells']], [100, 100])
        self.assertGreater(datetime.fromisoformat(row['received_utc']), VALID)
        meta = copy.deepcopy(row['metadata'])
        meta.update(forecastTime=60, indicatorOfUnitOfTimeRange=0)
        validate_metadata(meta, ISSUE, VALID)
        for key, value in [('dataDate', 20261220), ('parameterNumber', 2), ('tablesVersion', 27), ('stepType', 'avg'), ('typeOfFirstFixedSurface', 'pl')]:
            bad = dict(meta, **{key: value})
            with self.assertRaises(ValueError):
                validate_metadata(bad, ISSUE, VALID)

    def test_generated_file(self):
        h = ec.codes_grib_new_from_samples('rotated_ll_sfc_grib2')
        try:
            for key, value in dict(Ni=2, Nj=2, centre='cwao', tablesVersion=4, localTablesVersion=1, discipline=0, parameterCategory=6, parameterNumber=1, dataDate=20261221, dataTime=0, forecastTime=1, indicatorOfUnitOfTimeRange=1, bitmapPresent=1).items():
                ec.codes_set(h, key, value)
            missing = ec.codes_get(h, 'missingValue')
            ec.codes_set_values(h, [0, 100, missing, 42])
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / 'synthetic.grib2'
                path.write_bytes(ec.codes_get_message(h))
                result = decode_file(path, expected_issue=ISSUE, expected_valid=VALID, received_utc=VALID)
                self.assertEqual(result['values'], [0, 100, None, 42])
                self.assertEqual(len(result['latitudes']), 4)
                path.write_bytes(b'<html>not grib</html>')
                with self.assertRaises(ValueError):
                    decode_file(path, expected_issue=ISSUE, expected_valid=VALID, received_utc=VALID)
        finally:
            ec.codes_release(h)

    def test_range(self):
        self.assertEqual(normalize_values([0, 9999], [1, 0]), [0, None])
        for value in [101, -1, float('nan')]:
            with self.assertRaises(ValueError):
                normalize_values([value], [1])

if __name__ == '__main__':
    unittest.main()
