"""Emit reproducible retained evidence and explicitly synthetic acceptance cases."""
import csv
import json
from . import EVIDENCE, SITES, compare_trajectory, clearance_interval

with (EVIDENCE/'18-jupiter-track/tracks.csv').open() as stream:
    tracks = list(csv.DictReader(stream))
print(json.dumps({'sites': [compare_trajectory(site, *coordinates,
    [t for t in tracks if t['site'] == site]) for site, coordinates in SITES.items()],
    'synthetic_acceptance': [clearance_interval(a,8,10) for a in (12,9)]}, indent=2))
