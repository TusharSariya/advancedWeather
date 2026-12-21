import copy
import json
from fractions import Fraction
from replay import HERE, ROOT, run, validate, paired, snapshot, at

a=run()
assert a==run()==json.loads((HERE/'expected.json').read_text())
assert [o['usable_minutes'] for o in a['options']]==[20,20,5]
assert [o['success'] for o in a['options']]==[True,True,False]
assert a['cases']['drive_delay']['usable_minutes']==5
assert a['cases']['early_return']['usable_minutes']==0
assert a['cases']['closed']['success'] is False
assert a['cases']['unknown']['success'] is None
assert a['cases']['missing_sightline']['usable_minutes'] is None
records=json.loads((ROOT/'16-snapshot-time/examples.json').read_text())
records[1]['content_id']='changed after cutoff'
assert snapshot.select(records,at(0))==a['forecast_selection']
for key,value in [('sample',99),('units','percent'),('valid',at(180)),('requested',[0,0]),('site','other')]:
    bad=copy.deepcopy(a['ensemble']); bad[0][key]=value
    try: validate(bad)
    except ValueError: pass
    else: raise AssertionError(key)
scenarios=[(Fraction(r['weight']),int(r['away']),int(r['home'])) for r in a['scoring']['scenarios']]
assert paired.score(scenarios)[0]==tuple(Fraction(n,100) for n in (67,52,15,24,9))
assert paired.score(scenarios)==paired.score([(w/2,x,y) for w,x,y in scenarios for _ in range(2)])
assert paired.score([(Fraction(1),None,1)])[2]==(-1,0)
print('PASS deterministic replay, 768 keyed member rows, 20/20/5 minutes, access and deadline failures, late revision, invalid joins, paired counts and unknowns')
