import copy
import json
from fractions import Fraction
from replay import HERE, ROOT, run, validate, paired, snapshot, at

a=run()
assert a==run()
expected=json.loads((HERE/'expected.json').read_text())
assert {k:v for k,v in a.items() if k!='ensemble'}==expected['trace']
import hashlib
assert hashlib.sha256(json.dumps(a['ensemble'],sort_keys=True).encode()).hexdigest()==expected['ensemble_sha256']
assert [o['usable_minutes'] for o in a['options']]==[20,20,5]
assert [o['success'] for o in a['options']]==[True,True,False]
assert a['cases']['drive_delay']['usable_minutes']==5
assert a['cases']['early_return']['usable_minutes']==0
assert a['cases']['closed']['success'] is False
assert a['cases']['unknown']['success'] is None
assert a['cases']['missing_sightline']['usable_minutes'] is None
records=json.loads((ROOT/'16-snapshot-time/examples.json').read_text())
late=next(r for r in records if r['id']=='B')
assert late['received']['utc']=='2027-01-10T00:10:00Z'
late['content_id']='changed after cutoff'
assert snapshot.select(records,at(0))==a['forecast_selection']
for key,value in [('sample',99),('sample',False),('units','percent'),('valid',at(180)),('requested',[0,0]),('site','other'),('run',at(20)),('available',at(-1)),('received',at(-1)),('selected',[0,0]),('value',float('nan')),('provider','other'),('lead',99),('original_times',{}),('original_times',{'run':at(0)}),('original_times',dict(a['ensemble'][0]['original_times'],extra=at(0)))]:
    bad=copy.deepcopy(a['ensemble']); bad[0][key]=value
    try: validate(bad)
    except ValueError: pass
    else: raise AssertionError(key)
scenarios=[(Fraction(r['weight']),int(r['away']),int(r['home'])) for r in a['scoring']['scenarios']]
assert paired.score(scenarios)[0]==tuple(Fraction(n,100) for n in (67,52,15,24,9))
assert paired.score(scenarios)==paired.score([(w/2,x,y) for w,x,y in scenarios for _ in range(2)])
assert paired.score([(Fraction(1),None,1)])[2]==(-1,0)


# The actual adapter crosses December/January and preserves elapsed time exactly.
from datetime import datetime, timedelta
shift=datetime.fromisoformat(at(0))-datetime.fromisoformat('2026-12-20T10:00:00+00:00')
for row in a['ensemble']:
    for key in ('run','release','available','valid'):
        assert datetime.fromisoformat(row[key])-datetime.fromisoformat(row['original_times'][key])==shift
# This frozen clock has no leap day. Reject a different-month original date.
bad=copy.deepcopy(a['ensemble'])
bad[0]['original_times']['valid']='2026-11-20T11:00:00+00:00'
try: validate(bad)
except ValueError: pass
else: raise AssertionError('wrong original month accepted')

from replay import travel_gain, summary
changed=copy.deepcopy(a)
changed['options'][1]['usable_minutes']=11
changed['cases']['drive_delay']['usable_minutes']=2
changed['scoring']['counts']['rescues']=17
changed['travel_gain_minutes']=travel_gain(changed['options'])
assert changed['travel_gain_minutes']==-9
text=summary(changed)
assert '11 usable minutes' in text and 'adds -9 usable minutes' in text
assert '2 usable minutes' in text and '17 rescues' in text
assert 'None minutes' not in text and 'Confirmation is needed' in text
assert 'Ineligible because access is closed' in text and 'Sightline evidence is unknown' in text
changed['options'][0]['usable_minutes']=None
assert travel_gain(changed['options']) is None
for option in a['options']:
    for context in option['coarse_terrain_context']:
        assert context['actual_clearance']=='unknown'
        assert context['local_obstruction']=='unknown'
        assert abs(float(context['elevation_deg'])-context['interpolated_terrain_deg']-context['centre_margin_deg'])<1e-10

print('PASS deterministic replay, provenance, routing, coarse terrain context, derived summaries, mutation checks and late revision')
