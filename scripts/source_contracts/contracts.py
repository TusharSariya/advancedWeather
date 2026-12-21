"""Provider-independent, offline OpenAPI 3.1 and operation-bound example tools.

All references must be local JSON pointers. No resolver may fetch a network resource.
Functions accept caller-owned documents and have no filesystem side effects.
"""
from copy import deepcopy
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from openapi_spec_validator import validate as validate_openapi

HTTP_METHODS = frozenset({'get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'})
DOCUMENT_URI = 'urn:source-contract:document'


def pointer(document, reference):
    """Resolve a local JSON pointer, rejecting remote and malformed references."""
    if not reference.startswith('#/'):
        raise ValueError(f'Only local JSON pointers are supported: {reference}')
    result = document
    for token in reference[2:].split('/'):
        token = token.replace('~1', '/').replace('~0', '~')
        result = result[int(token)] if isinstance(result, list) else result[token]
    return result


def check_references(document):
    """Check every reference before invoking tools that could otherwise resolve URLs."""
    def visit(value):
        if isinstance(value, dict):
            for name, child in value.items():
                if name in ('$ref', '$dynamicRef'):
                    pointer(document, child)
                elif name == '$id' and child != DOCUMENT_URI:
                    raise ValueError('Nested $id is outside the supported local-reference profile')
                else:
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)
    visit(document)


def operations(document):
    """Map operation IDs to operations, rejecting missing or duplicate identities."""
    result = {}
    for path, item in document['paths'].items():
        for method, operation in item.items():
            if method not in HTTP_METHODS:
                continue
            name = operation['operationId']
            if name in result:
                raise ValueError(f'Duplicate operationId: {name}')
            result[name] = (method, path, operation)
    return result


def example_media(document, example):
    """Find the exact operation/direction/status/media target; never match by schema."""
    method, _, operation = operations(document)[example['operationId']]
    if example['method'] != method:
        raise ValueError('Example method does not match operation')
    direction = example['direction']
    if direction == 'request':
        if 'status' in example:
            raise ValueError('Request example cannot have a response status')
        target = operation['requestBody']
    elif direction == 'response':
        status = example['status']
        target = operation['responses'][status]
    else:
        raise ValueError(f'Unknown example direction: {direction}')
    if '$ref' in target:
        target = pointer(document, target['$ref'])
    return target['content'][example['mediaType']]


def validate_example(document, example):
    """Validate one body against its selected native schema with a local registry."""
    check_references(document)
    media = example_media(document, example)
    registry = Registry().with_resource(
        DOCUMENT_URI, Resource.from_contents(document, default_specification=DRAFT202012))
    # The root reference establishes the scope for relative #/components references.
    schema_document = deepcopy(document)
    schema_document['x-example-schema'] = media['schema']
    registry = registry.with_resource(
        DOCUMENT_URI, Resource.from_contents(schema_document, default_specification=DRAFT202012))
    validator = Draft202012Validator(
        {'$ref': DOCUMENT_URI + '#/x-example-schema'}, registry=registry)
    validator.validate(example['value'])


def attach_examples(document, examples):
    """Return a copy with examples attached only to their declared HTTP direction."""
    result = deepcopy(document)
    seen = set()
    for example in examples:
        if example['id'] in seen:
            raise ValueError(f'Duplicate example id: {example["id"]}')
        seen.add(example['id'])
        validate_example(result, example)
        media = example_media(result, example)
        media.setdefault('examples', {})[example['id']] = {
            'summary': example.get('summary', 'Synthetic; no provider request'),
            'value': deepcopy(example['value']),
        }
    return result


def validate_contract(document, examples):
    """Validate structure, references, body examples and exact embedded-example sync."""
    if document.get('openapi') != '3.1.0':
        raise ValueError('This tool supports OpenAPI 3.1.0 documents')
    check_references(document)
    validate_openapi(document)
    operations(document)
    seen = set()
    for example in examples:
        if example['id'] in seen:
            raise ValueError('Duplicate example id')
        seen.add(example['id'])
        try:
            validate_example(document, example)
        except Exception as error:
            raise ValueError(f'Example {example["id"]}: {error}') from error
        embedded = example_media(document, example)['examples'][example['id']]['value']
        if embedded != example['value']:
            raise ValueError(f'Embedded example differs: {example["id"]}')
    expected = {
        (e['operationId'], e['direction'], e.get('status'), e['mediaType'], e['id'])
        for e in examples
    }
    actual = set()
    for name, (_, _, operation) in operations(document).items():
        targets = [('request', None, operation.get('requestBody', {}))]
        targets.extend(('response', status, body)
                       for status, body in operation['responses'].items())
        for direction, status, body in targets:
            if '$ref' in body:
                body = pointer(document, body['$ref'])
            for media_type, media in body.get('content', {}).items():
                if 'example' in media:
                    raise ValueError('Use named examples and a sidecar entry, not singular example')
                for example_id in media.get('examples', {}):
                    actual.add((name, direction, status, media_type, example_id))
    if actual != expected:
        raise ValueError(f'Example sync mismatch: extra={actual - expected}, missing={expected - actual}')
    return len(examples)
