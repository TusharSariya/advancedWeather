import json,sys
from pathlib import Path
p=Path(__file__).parent
sys.path.insert(0,str(p/'routes'))
from recipes import matrix
f=json.loads((p/'fixture.json').read_text())
def select(received,available=True):
    return matrix(f['elements']) if available and received and received<='2027-01-10T00:00:00Z' else None
r=select(f['received'])
assert len(r)==4 and r[(0,1)]==(120,100) and r[(1,1)] is None
assert select(None) is None and select('2027-01-10T00:10:00Z') is None
assert select(f['received'],False) is None
for bad in [f['elements'][:-1],f['elements']+[f['elements'][0]],[dict(x,duration=None) for x in f['elements']]]:
    try:matrix(bad)
    except ValueError:pass
    else:raise AssertionError('malformed matrix accepted')
print('PASS dimensions, traffic separation, failed element, late/unknown receipt, outage, duplicate and malformed duration')
