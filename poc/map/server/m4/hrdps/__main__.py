import argparse
import json
from pathlib import Path
from . import plan, acquire

parser = argparse.ArgumentParser(description='Default is offline exact plan; live is operator-only after review.')
parser.add_argument('--live', action='store_true')
parser.add_argument('--rights', type=Path)
parser.add_argument('--expires', type=float)
args = parser.parse_args()
if args.live:
    if args.rights is None or args.expires is None:
        parser.error('reviewed rights JSON and fixed retention expiry required')
    print(json.dumps(acquire(json.loads(args.rights.read_text()), args.expires), indent=2))
else:
    print(json.dumps(dict(files=plan(), requests=15, bytes=125829120, seconds=180, providerCost=0, live=False), indent=2))
