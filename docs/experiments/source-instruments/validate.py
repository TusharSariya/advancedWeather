import json
from pathlib import Path
from jsonschema import Draft202012Validator
p=Path(__file__).parent
schema=json.loads((p/'record.schema.json').read_text())
Draft202012Validator.check_schema(schema)
v=Draft202012Validator(schema)
rows=json.loads((p/'fixture.json').read_text())
v.validate(rows)
assert not v.is_valid([dict(rows[0],clock_error_s=-1)])
assert not v.is_valid([dict(rows[0],measurement='clear')])
print('PASS schema and invalid uncertainty/type checks')
