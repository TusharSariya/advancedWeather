"""Offline schema and source checks; use shared validation environment."""
import copy
import csv
import json
import re
from pathlib import Path
from jsonschema import Draft202012Validator
import proof

root = Path(__file__).resolve().parent
schema = json.loads((root/'native/record.schema.json').read_text())
Draft202012Validator.check_schema(schema)
validator = Draft202012Validator(schema)
examples = json.loads((root/'native/examples.json').read_text())
for sample in examples:
    validator.validate(sample)
for field, value in [('height', '8m'), ('height', 0), ('num_floors', 2.5), ('geometry', {'type':'Point','coordinates':[1,2]})]:
    bad = copy.deepcopy(examples[0]); bad[field] = value
    if not list(validator.iter_errors(bad)):
        raise AssertionError(field)
bad = copy.deepcopy(examples[1]); del bad['building_id']
if not list(validator.iter_errors(bad)):
    raise AssertionError('part without parent')
for nullable in ('height','num_floors','sources'):
    good=copy.deepcopy(examples[0]); good[nullable]=None; validator.validate(good)
with (root/'routes.csv').open(newline='') as stream:
    rows=list(csv.DictReader(stream))
for row in rows:
    if len(row)!=11 or None in row or not all(row.values()) or row['source']!='buildings':
        raise AssertionError('CSV shape')
    for col in ('live','replay'):
        if row[col] not in {'supported','limited','unsupported','unknown'}:
            raise AssertionError(col)
for doc in root.rglob('*.md'):
    for target in re.findall(r'\]\(([^)]+)\)',doc.read_text()):
        if '://' not in target and not target.startswith('#'):
            if not (doc.parent/target.split('#')[0]).exists():
                raise AssertionError((doc,target))
proof.main()
print('PASS native schema positives and negatives; CSV and local Markdown links')
