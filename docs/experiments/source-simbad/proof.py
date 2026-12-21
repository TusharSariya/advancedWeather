"""Synthetic identity, units and availability checks."""
import json,runpy
from pathlib import Path
P=Path(__file__).parent
read=runpy.run_path(str(P/'tap/recipes.py'))['read']
def select(r,available=True):
    if not available or len(r['ids'])!=1 or not r['received'] or r['received']>'2027-01-10T00:00:00Z': return None
    return dict(ra=r['ra_hours']*15,epoch=r['epoch'],frame=r['frame'],motion_known=r['pmra'] is not None and r['pmdec'] is not None)
r=json.loads((P/'fixture.json').read_text());s=select(r)
assert s['ra']==30 and s['epoch']=='J2000.0' and not s['motion_known']
for change in ({'ids':['a','b']},{'received':None},{'received':'2027-01-10T00:10:00Z'}):assert select(dict(r,**change)) is None
assert select(r,False) is None
ex=json.loads((P/'tap/examples.json').read_text())
assert read(ex[1]['value'])==[['Synthetic star','30','20']]
assert read(ex[3]['value'])==[]
for text in [ex[2]['value'],ex[1]['value'].replace('value="OK"','value="OVERFLOW"'),'<broken']:
    try:read(text)
    except (ValueError,Exception):pass
    else:raise AssertionError('invalid result accepted')
print('PASS hours, epoch, ambiguity, unknown motion, late/missing receipt, outage and XML cases')

runpy.run_path(str(P/'availability_check.py'))['check'](r)

record_reader=runpy.run_path(str(P/'tap/recipes.py'))['read_record']
metadata=record_reader(ex[1]['value'])
assert metadata['fields'][1]['unit']=='deg'
assert metadata['fields'][1]['datatype']=='double'
assert metadata['raw_xml']==ex[1]['value']
augmented=ex[1]['value'].replace('<TABLE>', '<TABLE><PARAM name="frame" datatype="char" arraysize="*" value="ICRS"/><PARAM name="epoch" datatype="char" arraysize="*" value="J2000.0"/>')
assert [p['value'] for p in record_reader(augmented)['params']]==['ICRS','J2000.0']
assert 'unit' not in record_reader(ex[1]['value'].replace(' unit="deg"',''))['fields'][1]
print('PASS native FIELD attributes, contextual PARAMs, raw XML and absent units retained')
