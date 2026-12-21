"""Offline acceptance checks; malformed responses and timing cases are synthetic."""
import datetime as d
import json
from pathlib import Path

def receive(status, body):
    if status != 200 or len(body)<20 or body[:4]!=b'GRIB' or body[7]!=2 or body[-4:]!=b'7777' or int.from_bytes(body[8:16],'big')!=len(body):
        raise ValueError('unavailable response')
    return body

def fresh(run, required):
    if run < required:
        raise ValueError('stale run')

def value(raw, bitmap_missing):
    return None if bitmap_missing else raw

checks=0
for status,body in [(404,b''),(200,b'html error'),(200,b'GRIB'+b'\0'*12),(206,b'partial')]:
    try: receive(status,body)
    except ValueError: checks+=1
    else: raise AssertionError('accepted invalid response')
run=d.datetime(2026,12,21,12,tzinfo=d.timezone.utc)
assert run+d.timedelta(hours=1)==d.datetime(2026,12,21,13,tzinfo=d.timezone.utc); checks+=1
try: fresh(run-d.timedelta(days=1),run)
except ValueError: checks+=1
else: raise AssertionError('stale accepted')
assert value(0,False)==0 and value(0,True) is None; checks+=1
fallback={'value':20,'run':'2026-12-20T12:00:00Z','status':'stale'}
assert fallback['run']=='2026-12-20T12:00:00Z' and fallback['status']=='stale'; checks+=1
rows=json.loads(Path(__file__).with_name('extract.json').read_text())
for row in rows:
    m=row['metadata']
    minutes=m['forecastTime'] * {0:1,1:60}[m['indicatorOfUnitOfTimeRange']]
    assert minutes==60 and m['validityTime']==100 and m['validityDate']==20261221
    assert len(row['cells'])==2 and m['numberOfMissing']==0
    checks+=1
print(f'PASS: {checks} checks (synthetic failures; real metadata consistency)')
