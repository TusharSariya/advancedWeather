"""Offline WN3 validation, layered on reusable body-contract checks."""
import ast
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2] / 'scripts' / 'source_contracts'))
from contracts import validate_contract, validate_example, operations
from jsonschema import ValidationError


def must_reject(spec, example):
    try:
        validate_example(spec, example)
    except ValidationError:
        return
    raise AssertionError('Invalid sample was accepted')


def main():
    count = 0
    specs = {}
    examples = {}
    for folder in ['earth-engine', 'bigquery', 'cloud-storage']:
        spec = json.loads((ROOT / folder / 'openapi.json').read_text())
        samples = json.loads((ROOT / folder / 'examples.json').read_text())
        validate_contract(spec, samples)
        count += len(operations(spec))
        specs[folder], examples[folder] = spec, samples
    assert count == 9, 'Pilot must preserve nine real operations'
    bq = specs['bigquery']
    response = {'id': 'test', 'operationId': 'bigquery_jobs_get', 'method': 'get',
                'direction': 'response', 'status': '200', 'mediaType': 'application/json',
                'value': {'configuration': {'query': {}}}}
    validate_example(bq, response)  # Native Job response does not require request SQL.
    insert = {**response, 'operationId': 'bigquery_jobs_insert', 'method': 'post', 'direction': 'request'}
    del insert['status']
    must_reject(bq, insert)
    must_reject(bq, {**insert, 'value': {'configuration': {'query': {'query': 3}}}})
    request = {'id': 'test', 'operationId': 'bigquery_jobs_query', 'method': 'post',
               'direction': 'request', 'mediaType': 'application/json', 'value': {}}
    must_reject(bq, request)
    must_reject(bq, {**request, 'value': {'query': 5}})
    must_reject(bq, {**request, 'direction': 'response', 'status': '200', 'value': {'jobComplete': 'yes'}})
    result = next(e['value'] for e in examples['bigquery']
                  if e['operationId'] == 'bigquery_jobs_query' and e['direction'] == 'response' and e['status'] == '200')
    assert len(result['rows']) == 6
    assert all(len(row['f']) == len(result['schema']['fields']) for row in result['rows'])
    ee = next(e['value']['result'] for e in examples['earth-engine']
              if e['operationId'] == 'earthengine_projects_value_compute' and e['direction'] == 'response' and e['status'] == '200')
    with (ROOT / 'earth-engine' / 'export-example.csv').open() as file:
        csv_rows = list(csv.DictReader(file))
    assert len(ee['features']) == len(csv_rows) == 6
    for feature, row in zip(ee['features'], csv_rows):
        assert feature['properties']['site'] == row['site']
        assert feature['properties']['forecast_hour'] == int(row['forecast_hour'])
        assert feature['properties']['total_cloud_cover_mean'] == float(row['total_cloud_cover_mean'])
    for file in ROOT.rglob('*.py'):
        ast.parse(file.read_text())
    for file in ROOT.rglob('*.md'):
        for target in re.findall(r'\]\(([^)]+)\)', file.read_text()):
            if not target.startswith(('https:', 'http:', '#')):
                assert (file.parent / target.split('#')[0]).exists(), (file, target)
    subprocess.run([sys.executable, '-B', str(ROOT / 'proof.py')], check=True)
    print('PASS WN3: 9 operations, native examples, request-only SQL, malformed types, six-row outputs, links and syntax')


if __name__ == '__main__':
    main()
