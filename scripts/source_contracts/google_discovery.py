"""Convert a selected service's local Google Discovery document to OpenAPI 3.1.

Pure conversion only: no downloads, output paths, dataset configuration or examples.
Callers must refine URI templates and service-specific semantic requirements.
"""
from copy import deepcopy


def convert(discovery, method_ids, *, title, checked_utc):
    service = discovery['name']
    requested = set(method_ids)
    found = set()
    used_schemas = set()

    def schema(node):
        if '$ref' in node:
            used_schemas.add(node['$ref'])
            return {'$ref': f'#/components/schemas/{service}_{node["$ref"]}'}
        result = {}
        for key, value in node.items():
            if key in ('id', 'location', 'annotations', 'required', 'default'):
                continue
            if key == 'properties':
                result[key] = {name: schema(child) for name, child in value.items()}
            elif key in ('items', 'additionalProperties') and isinstance(value, dict):
                result[key] = schema(value)
            elif key in ('minimum', 'maximum'):
                result[key] = float(value)
            elif key == 'type' and value == 'any':
                continue
            else:
                result[key] = deepcopy(value)
        return result

    spec = {
        'openapi': '3.1.0', 'info': {'title': title, 'version': checked_utc},
        'paths': {}, 'components': {'schemas': {}, 'securitySchemes': {
            'googleOAuth': {'type': 'oauth2', 'flows': {'authorizationCode': {
                'authorizationUrl': 'https://accounts.google.com/o/oauth2/v2/auth',
                'tokenUrl': 'https://oauth2.googleapis.com/token',
                'scopes': {'https://www.googleapis.com/auth/cloud-platform':
                           'Service access; IAM and dataset entitlement are separate'},
            }}},
        }},
    }

    def visit(resource):
        for method in resource.get('methods', {}).values():
            if method['id'] not in requested:
                continue
            found.add(method['id'])
            path = '/' + discovery.get('servicePath', '') + method['path'].replace('{+', '{')
            operation = {
                'operationId': method['id'].replace('.', '_'),
                'summary': method['id'], 'description': method.get('description', ''),
                'x-evidence': {
                    'url': f'https://{service}.googleapis.com/$discovery/rest?version={discovery["version"]}',
                    'revision': discovery['revision'], 'checked_utc': checked_utc,
                },
                'servers': [{'url': discovery['rootUrl'].rstrip('/')}],
                'security': [{'googleOAuth': ['https://www.googleapis.com/auth/cloud-platform']}],
                'parameters': [
                    {'name': name, 'in': param['location'], 'required': param.get('required', False),
                     'description': param.get('description', ''), 'schema': schema(param)}
                    for name, param in method.get('parameters', {}).items()
                ],
                'responses': {'200': {
                    'description': 'Provider response; inspect completion and service-level error fields.',
                    'content': {'application/json': {'schema': schema(method.get('response', {}))}},
                }},
            }
            if 'request' in method:
                operation['requestBody'] = {
                    'required': True, 'content': {'application/json': {'schema': schema(method['request'])}}}
            spec['paths'].setdefault(path, {})[method['httpMethod'].lower()] = operation
        for child in resource.get('resources', {}).values():
            visit(child)

    visit(discovery)
    if found != requested:
        raise ValueError(f'Discovery methods missing: {sorted(requested - found)}')
    completed = set()
    while used_schemas - completed:
        name = min(used_schemas - completed)
        completed.add(name)
        spec['components']['schemas'][f'{service}_{name}'] = schema(discovery['schemas'][name])
    return spec
