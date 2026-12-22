"""Explicit offline acceptance check; requires the permitted private cache."""
from extensions.m4_observations import archive
row=archive()['stations'][0]
assert row['visibilityKm']==24.1 and row['temperatureC']==-2.5
assert row['validUtc']=='2026-12-22T03:00:00Z' and row['rowCount']==8520
assert row['status']=='stale'
assert archive('2026-12-22T04:00:00Z')['stations'][0]['status']=='late'
assert archive()['stations'][0]==row
print('PASS native values, UTC, age, late receipt and cache reuse')
page=archive(offset=24)['stations'][0]
assert page['offset']==24 and len(page['history'])==24
assert page['validUtc']=='2026-12-21T03:00:00Z'
assert page['history'][0]['temperatureC']==page['temperatureC']
assert archive(offset=8519)['stations'][0]['validUtc']=='2026-01-01T04:00:00Z'
assert len(archive(offset=8519)['stations'][0]['history'])==1
assert not archive(offset=-1)['stations']
assert not archive(offset=8520)['stations']
print('PASS archive pagination, first/last hour and invalid offsets')
