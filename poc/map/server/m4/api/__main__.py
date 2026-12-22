"""Offline bounded expected-key comparison; never purchases or acquires."""
import argparse
import json
from . import preflight
p=argparse.ArgumentParser()
p.add_argument('--keys',required=True,help='JSON file containing 1–100 expected cache Key objects')
p.add_argument('--cutoff',required=True)
a=p.parse_args()
try:
    with open(a.keys) as stream: keys=json.load(stream)
    print(json.dumps(preflight(keys,a.cutoff)))
except Exception:
    print(json.dumps({'admitted':False,'reason':'Invalid bounded key input or unavailable cache'}))
    raise SystemExit(1)
