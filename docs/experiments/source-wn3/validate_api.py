"""Offline validation; install validation tools only in a temporary environment."""
import ast,json,csv
from pathlib import Path
from jsonschema import Draft202012Validator,RefResolver,ValidationError
from openapi_spec_validator import validate
ROOT=Path(__file__).parent
for service in ['earthengine','bigquery','storage']:
 spec=json.loads((ROOT/(service+'.openapi.json')).read_text());validate(spec)
 examples=json.loads((ROOT/(service+'.examples.json')).read_text())
 for item in examples:
  Draft202012Validator(spec['components']['schemas'][item['schema']],resolver=RefResolver.from_schema(spec)).validate(item['value'])
 for path,item in spec['paths'].items():
  for op in item.values():
   for param in op.get('parameters',[]):
    if param['in']=='path':assert '{'+param['name']+'}' in path and param['required']
   assert op['x-evidence'] and op['responses']['default']
 if service=='bigquery':
  validator=Draft202012Validator(spec['components']['schemas']['bigquery_QueryResponse'],resolver=RefResolver.from_schema(spec))
  try:validator.validate({'jobComplete':'yes'})
  except ValidationError:pass
  else:raise AssertionError('invalid boolean accepted')
  request_validator=Draft202012Validator(spec['components']['schemas']['bigquery_QueryRequest'],resolver=RefResolver.from_schema(spec))
  try:request_validator.validate({'useLegacySql':False})
  except ValidationError:pass
  else:raise AssertionError('missing query accepted')
  result=next(e['value'] for e in examples if e['schema']=='bigquery_QueryResponse')
  assert len(result['rows'])==6 and all(len(r['f'])==len(result['schema']['fields']) for r in result['rows'])
 if service=='earthengine':
  result=next(e['value'] for e in examples if e['schema']=='earthengine_ComputeValueResponse')['result']
  assert len(result['features'])==6
for f in ROOT.glob('*.py'):ast.parse(f.read_text())
with (ROOT/'export-example.csv').open() as f:assert len(list(csv.DictReader(f)))==6
print('PASS three independent OpenAPI 3.1 specs, examples, negative type, matched six-row shapes, paths and syntax')
