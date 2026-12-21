"""Synthetic checks, no device access."""
import json
from pathlib import Path
from recipes import eligible, sqm
rows=json.loads((Path(__file__).parent/'fixture.json').read_text())
assert all(eligible(r) for r in rows)
assert len({r['device'] for r in rows})==2
assert len({r['measurement'] for r in rows})==2
assert all(r['measurement'] not in ('visual','telescope_quality') for r in rows)
for patch in ({'health':'failed'},{'clock_error_s':None},{'clock_error_s':2},{'calibration':None},{'received':None},{'received':'2027-01-10T00:10:00Z'}):
 assert not eligible(dict(rows[0],**patch))
assert not eligible(rows[0],available=False)
line='r, 20.40m,0000000001Hz,0000460800c,0000001.000s, 010.0C\r\n'
assert sqm(line)['magnitude']==20.4
assert sqm(line.replace('20.40m','00.00m'))['magnitude'] is None
try: sqm(line[:-2])
except ValueError: pass
else: raise AssertionError('truncated response accepted')
print('PASS identity, intervals, health, clock, outcome separation, cutoff, unknown, outage and serial checks')
from availability_check import check
check(rows)
