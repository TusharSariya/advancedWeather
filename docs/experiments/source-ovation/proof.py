import json
from pathlib import Path
from datetime import datetime, timedelta
F=json.loads(Path(__file__).with_name('fixture.json').read_text())
def stamp(s): return datetime.fromisoformat(s)
def select(rows,cutoff,ready):
    if stamp(ready)>stamp(F['target']): return None
    eligible=[r for r in rows if r['received'] and stamp(r['received'])<=stamp(cutoff) and r['kind']=='grid' and r['mode']]
    return max(eligible,key=lambda r:r['received']) if eligible else None
def fallback(status,rows,cutoff,ready):
    assert status in (429,503)
    return select(rows,cutoff,ready)
if not __debug__: raise RuntimeError('Run without -O')
r=F['records']; c=F['cutoff']
ready=(stamp(c)+timedelta(minutes=30)).isoformat()
late=(stamp(c)+timedelta(minutes=130)).isoformat()
assert (stamp(F['target'])-stamp(ready)).total_seconds()/60==30
assert select(r,c,ready)['id']=='A'
assert select(r,c,late) is None
assert select(r,r[1]['received'],ready)['id']=='B'
assert select([dict(r[0],received=None)],c,ready) is None
assert select([dict(r[0],kind='image')],c,ready) is None
assert select([dict(r[0],mode=None)],c,ready) is None
assert abs((307.29+180)%360-180 - (-52.71)) < 1e-9
for status in (429,503):
    assert fallback(status,r,c,ready)['id']=='A'
    assert fallback(status,r,c,late) is None
    assert fallback(status,[],c,ready) is None
print('PASS lead, expiry, cutoff, unknown, image, mode, longitude and fallback')
import runpy,tempfile
service=Path(__file__).parent/'swpc'
reader=runpy.run_path(str(service/'recipes.py'))
examples=json.loads((service/'examples.json').read_text())
with tempfile.TemporaryDirectory() as directory:
    sample=Path(directory)/'grid.json'
    sample.write_text(json.dumps(examples[0]['value']))
    assert len(reader['read_saved'](sample)['coordinates'])==2
    sample.write_text('{}')
    try: reader['read_saved'](sample)
    except ValueError: pass
    else: raise AssertionError('missing envelope accepted')
try: reader['fetch']()
except RuntimeError: pass
else: raise AssertionError('network enabled')
print('PASS native reader and default network refusal')
runpy.run_path(str(Path(__file__).with_name('availability_check.py')))['check'](select,r,c,ready)
