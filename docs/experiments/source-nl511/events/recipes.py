"""Offline reader and opt-in request description. Never sends a request."""
import json
from pathlib import Path


def request_plan():
    return {'method': 'GET', 'url': 'https://511nl.ca/api/v2/get/event',
            'query': {'key': 'REDACTED', 'format': 'json'}, 'headers': {}}


def decode(raw, status=200):
    if status != 200:
        raise ValueError('unavailable: do not substitute an empty feed')
    value = json.loads(raw)
    if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
        raise ValueError('expected event array')
    for event in value:
        if 'IsFullClosure' in event and type(event['IsFullClosure']) is not bool:
            raise ValueError('closure must be boolean')
    return value


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show-request', action='store_true')
    args = parser.parse_args()
    if args.show_request:
        print(json.dumps(request_plan(), indent=2))
    else:
        examples = json.loads(Path(__file__).with_name('examples.json').read_text())
        print(json.dumps(decode(json.dumps(examples[0]['value'])), indent=2))
