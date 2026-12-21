"""Validate one or more contract folders without network access."""
import argparse
import json
from pathlib import Path
from contracts import validate_contract


def validate_folder(folder):
    document = json.loads((folder / 'openapi.json').read_text())
    examples = json.loads((folder / 'examples.json').read_text())
    count = validate_contract(document, examples)
    print(f'PASS {folder}: OpenAPI 3.1 and {count} operation-bound examples')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs='+')
    args = parser.parse_args()
    for folder in args.folders:
        try:
            validate_folder(folder)
        except Exception as error:
            parser.exit(1, f'FAIL {folder}: {error}\n')


if __name__ == '__main__':
    main()
