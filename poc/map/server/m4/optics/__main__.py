import argparse
import json
from . import project, view
parser=argparse.ArgumentParser()
parser.add_argument('--project',action='store_true',help='Operator-only derived cache write; never acquires provider data')
args=parser.parse_args()
if args.project:project()
print(json.dumps(view(),indent=2))
