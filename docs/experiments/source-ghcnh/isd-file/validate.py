"""Offline JSON Schema checks using the shared validation environment."""
import json
import runpy
from pathlib import Path
from jsonschema import Draft202012Validator, ValidationError
p = Path(__file__).parent
schema = json.loads((p / 'schema.json').read_text())
Draft202012Validator.check_schema(schema)
v = Draft202012Validator(schema)
reader = runpy.run_path(str(p / 'recipes.py'))['read_record']
for case in json.loads((p / 'examples.json').read_text()):
    if 'error' not in case:
        record = reader(case['record'])
        v.validate(record)
        for bad in ({**record, 'visibility_m': '10000'}, {k:x for k,x in record.items() if k != 'quality'}, {**record, 'visibility_m': -1}):
            try:
                v.validate(bad)
            except ValidationError:
                pass
            else:
                raise AssertionError('Invalid native slice accepted')
print('PASS native ISD JSON Schema positives and type/required/range negatives')
