"""Explicit offline preflight; no purchase or acquisition path."""
import argparse
import json
from extensions.m3_packages import Reader, package
p = argparse.ArgumentParser()
p.add_argument('--package', required=True)
args = p.parse_args()
try:
    item = package(Reader(), args.package)
    print(json.dumps({'cachedFrames':len(item['manifest']['frames']), 'missingSubset':[], 'admitted':False, 'reason':'Acquisition disabled', 'providerRequests':0}))
except Exception:
    print(json.dumps({'admitted':False,'reason':'Package unavailable', 'providerRequests':0}))
    raise SystemExit(1)
