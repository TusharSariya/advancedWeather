"""Generate three independent WN3 service specs from local public Discovery files.

Only reads the supplied directory and local examples; no requests or intermediate files.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parents[2] / 'scripts' / 'source_contracts'))
from contracts import attach_examples
from google_discovery import convert

SERVICES = {
    'earthengine': ('earth-engine', ['projects.value.compute', 'projects.table.export', 'projects.operations.get']),
    'bigquery': ('bigquery', ['jobs.query', 'jobs.insert', 'jobs.get', 'jobs.getQueryResults']),
    'storage': ('cloud-storage', ['objects.get', 'objects.list']),
}


def refine(document, service):
    """WN3 pilot choices, not generic guarantees about all Google APIs."""
    paths = {}
    for path, item in document['paths'].items():
        if path == '/v1/{name}':
            path = '/v1/projects/{projectId}/operations/{operationId}'
            item['get']['parameters'] = [
                p for p in item['get']['parameters'] if p['name'] != 'name'
            ] + [{'name': name, 'in': 'path', 'required': True,
                  'schema': {'type': 'string', 'pattern': '^[^/]+$'}}
                 for name in ['projectId', 'operationId']]
        elif '/{project}/' in path:
            path = path.replace('/{project}/', '/projects/{projectId}/')
            for operation in item.values():
                for parameter in operation['parameters']:
                    if parameter['name'] == 'project':
                        parameter.update(name='projectId', description='Project ID without projects/ prefix.',
                                         schema={'type': 'string', 'pattern': '^[^/]+$'})
        for operation in item.values():
            operation['responses']['default'] = {
                'description': 'HTTP error. Inspect reason: invalid input, auth, entitlement, quota or transient failure.',
                'content': {'application/json': {'schema': {
                    'type': 'object', 'properties': {'error': {'type': 'object', 'properties': {
                        'code': {'type': 'integer'}, 'message': {'type': 'string'},
                        'status': {'type': 'string'}, 'errors': {'type': 'array', 'items': {'type': 'object'}},
                    }}},
                }}},
            }
        paths[path] = item
    document['paths'] = paths
    schemas = document['components']['schemas']
    if service == 'earthengine':
        for name in ['ComputeValueRequest', 'ExportTableRequest']:
            schemas['earthengine_' + name]['required'] = ['expression']
    if service == 'bigquery':
        schemas['bigquery_QueryRequest']['required'] = ['query']
        # The WN3 recipe uses query jobs only; preserve other native schema fields,
        # but apply a request-only overlay so response Job records need no SQL.
        document['paths']['/bigquery/v2/projects/{projectId}/jobs']['post']['requestBody']['content']['application/json']['schema'] = {
            'allOf': [
                {'$ref': '#/components/schemas/bigquery_Job'},
                {'type': 'object', 'required': ['configuration'], 'properties': {
                    'configuration': {'type': 'object', 'required': ['query'],
                                      'properties': {'query': {'type': 'object', 'required': ['query']}}}}},
            ]}
    if service == 'storage':
        operation = paths['/storage/v1/b/{bucket}/o/{object}']['get']
        operation['parameters'] += [
            {'name': 'alt', 'in': 'query', 'schema': {'type': 'string', 'enum': ['json', 'media'], 'default': 'json'}},
            {'name': 'Range', 'in': 'header', 'description': 'Inclusive byte range, not geographic selection.',
             'schema': {'type': 'string', 'pattern': '^bytes=[0-9]+-[0-9]*$'}},
        ]
        binary = {'schema': {'type': 'string', 'format': 'binary'}}
        operation['responses']['200']['content']['application/octet-stream'] = binary
        operation['responses']['206'] = {'description': 'Partial media bytes.',
            'headers': {'Content-Range': {'schema': {'type': 'string'}}},
            'content': {'application/octet-stream': binary}}
        operation['responses']['416'] = {'description': 'Range not satisfiable; reconcile object generation and size.'}
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('discovery_directory', type=Path)
    args = parser.parse_args()
    for service, (folder, methods) in SERVICES.items():
        discovery = json.loads((args.discovery_directory / (service + '-discovery.json')).read_text())
        spec = convert(discovery, [service + '.' + method for method in methods],
                       title='WeatherNext 3 via Google ' + service, checked_utc='2026-12-21')
        spec['info']['description'] = 'Selected documented Google operations for WN3; not a dedicated weather API or live verification. See README.md.'
        examples = json.loads((ROOT / folder / 'examples.json').read_text())
        spec = attach_examples(refine(spec, service), examples)
        (ROOT / folder / 'openapi.json').write_text(json.dumps(spec, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    main()
