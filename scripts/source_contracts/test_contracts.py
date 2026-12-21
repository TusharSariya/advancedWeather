"""Tiny unrelated inventory API tests, all offline and in memory."""
from copy import deepcopy
import unittest
from jsonschema import ValidationError
from contracts import attach_examples, validate_contract, validate_example


def fixture():
    document = {
        'openapi': '3.1.0', 'info': {'title': 'Synthetic inventory', 'version': '1'},
        'paths': {'/items': {'post': {
            'operationId': 'addItem',
            'requestBody': {'required': True, 'content': {'application/json': {
                'schema': {'$ref': '#/components/schemas/Input'}}}},
            'responses': {'201': {'description': 'Created', 'content': {'application/json': {
                'schema': {'$ref': '#/components/schemas/Output'}}}}},
        }}},
        'components': {'schemas': {
            'Input': {'type': 'object', 'required': ['name'], 'additionalProperties': False,
                      'properties': {'name': {'type': 'string'}}},
            'Output': {'type': 'object', 'required': ['id'], 'additionalProperties': False,
                       'properties': {'id': {'type': 'integer'}}},
        }},
    }
    examples = [
        {'id': 'create', 'operationId': 'addItem', 'method': 'post', 'direction': 'request',
         'mediaType': 'application/json', 'value': {'name': 'pencil'}},
        {'id': 'created', 'operationId': 'addItem', 'method': 'post', 'direction': 'response',
         'status': '201', 'mediaType': 'application/json', 'value': {'id': 3}},
    ]
    return document, examples


class ContractTests(unittest.TestCase):
    def test_positive_and_no_mutation(self):
        document, examples = fixture()
        original = deepcopy(document)
        attached = attach_examples(document, examples)
        self.assertEqual(validate_contract(attached, examples), 2)
        self.assertEqual(document, original)

    def test_bad_type(self):
        document, examples = fixture()
        examples[1]['value']['id'] = '3'
        with self.assertRaises(ValidationError):
            validate_example(document, examples[1])

    def test_missing_field(self):
        document, examples = fixture()
        examples[0]['value'] = {}
        with self.assertRaises(ValidationError):
            validate_example(document, examples[0])

    def test_broken_and_remote_refs(self):
        for ref in ['#/components/schemas/Absent', 'https://invalid.example/schema']:
            document, examples = fixture()
            document['paths']['/items']['post']['requestBody']['content']['application/json']['schema']['$ref'] = ref
            with self.assertRaises((KeyError, ValueError)):
                validate_example(document, examples[0])

    def test_wrong_operation_method_status(self):
        for key, value in [('operationId', 'absent'), ('method', 'get'), ('status', '200')]:
            document, examples = fixture()
            example = examples[1]
            example[key] = value
            with self.assertRaises((KeyError, ValueError)):
                validate_example(document, example)

    def test_request_cannot_be_response(self):
        document, examples = fixture()
        example = examples[0]
        example.update(direction='response', status='201')
        with self.assertRaises(ValidationError):
            validate_example(document, example)

    def test_changed_embedded_example(self):
        document, examples = fixture()
        attached = attach_examples(document, examples)
        attached['paths']['/items']['post']['responses']['201']['content']['application/json']['examples']['created']['value'] = {'id': 4}
        with self.assertRaises(ValueError):
            validate_contract(attached, examples)

    def test_removed_sidecar_and_stray_operation(self):
        document, examples = fixture()
        attached = attach_examples(document, examples)
        with self.assertRaises(ValueError):
            validate_contract(attached, examples[:1])
        attached['paths']['/other'] = deepcopy(attached['paths']['/items'])
        attached['paths']['/other']['post']['operationId'] = 'otherItem'
        with self.assertRaises(ValueError):
            validate_contract(attached, examples)

    def test_no_aliasing(self):
        document, examples = fixture()
        attached = attach_examples(document, examples)
        examples[0]['value']['name'] = 'changed'
        embedded = attached['paths']['/items']['post']['requestBody']['content']['application/json']['examples']['create']['value']
        self.assertEqual(embedded, {'name': 'pencil'})

    def test_google_discovery_selection_and_isolation(self):
        from google_discovery import convert
        discovery = {
            'name': 'toy', 'version': 'v1', 'revision': '1',
            'servicePath': 'v1/', 'rootUrl': 'https://toy.example/',
            'resources': {'items': {'methods': {
                'get': {'id': 'toy.items.get', 'path': 'items/{id}', 'httpMethod': 'GET',
                        'parameters': {'id': {'type': 'string', 'location': 'path', 'required': True}},
                        'response': {'$ref': 'Item'}},
            }}},
            'schemas': {'Item': {'id': 'Item', 'type': 'object',
                                 'properties': {'id': {'type': 'string'}}}},
        }
        original = deepcopy(discovery)
        result = convert(discovery, ['toy.items.get'], title='Toy', checked_utc='2026-12-21')
        self.assertEqual(list(result['paths']), ['/v1/items/{id}'])
        self.assertEqual(discovery, original)
        with self.assertRaises(ValueError):
            convert(discovery, ['toy.absent'], title='Toy', checked_utc='2026-12-21')


if __name__ == '__main__':
    unittest.main()
