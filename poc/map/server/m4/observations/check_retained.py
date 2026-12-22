"""Explicit offline acceptance check; requires the permitted private cache."""
from extensions.m4_observations import archive
row=archive()['stations'][0]
assert row['visibilityKm']==24.1 and row['temperatureC']==-2.5
assert row['validUtc']=='2026-12-22T03:00:00Z' and row['rowCount']==8520
assert row['status']=='stale'
assert archive('2026-12-22T04:00:00Z')['stations'][0]['status']=='late'
assert archive()['stations'][0]==row
print('PASS native values, UTC, age, late receipt and cache reuse')
