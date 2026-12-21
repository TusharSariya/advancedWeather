"""Offline acceptance and negative checks for the synthetic routing fixture."""
import copy
import json
from pathlib import Path
from routing import evaluate, fallback, replay
P = Path(__file__).parent
f = json.loads((P/'fixture.json').read_text())
r = replay(f)
assert r == json.loads((P/'expected.json').read_text()) == replay(f)
o = f['options'][1]
s = f['scenarios'][0]
def run(option=o, scenario=s, deadline=f['return_by']):
    return evaluate(option,scenario,f['cutoff'],deadline)
assert [run(option=x)['usable_minutes'] for x in f['options']] == [20,20,5]
assert [run(option=x)['success'] for x in f['options']] == [True,True,False]
delayed = copy.deepcopy(s)
delayed['drive_delay']=15
assert run(scenario=delayed)['usable_minutes']==5
assert run(deadline='2027-01-10T02:55:00Z')['usable_minutes']==0
assert run(deadline='2027-01-10T02:55:00Z')['latest_end_utc']=='2027-01-10T01:30:00Z'
assert run(scenario=f['scenarios'][2])['reason']=='ineligible'
assert run(scenario=f['scenarios'][3])['success'] is None
late = copy.deepcopy(s)
late['receipt_utc']='2027-01-10T00:10:00Z'
a = run(scenario=late)
late['visible']['away']=[]
assert run(scenario=late)==a
late['drive_delay']=90
late['access']['away']='closed'
assert run(scenario=late)==a
late['access']['away']='unknown'
late['drive_delay']=None
assert run(scenario=late)==a
assert a['reason']=='scenario_unavailable' and a['success'] is None
# At the switch the newly received scenario can influence the new decision.
late['drive_delay']=90
late['access']['away']='closed'
assert fallback(o,late,'2027-01-10T00:15:00Z',f['return_by'],a)['updated']['reason']=='ineligible'
duplicate=copy.deepcopy(f)
duplicate['options'][2]['id']='now'
try:
    replay(duplicate)
    raise AssertionError('duplicate option accepted')
except ValueError as exc:
    assert str(exc)=='duplicate option'
backup = fallback(o,s,'2027-01-10T01:40:00Z',f['return_by'],run())
assert backup['updated']['usable_minutes']==0 and backup['original']==run()
assert r['summary']['now']['total_weight']==4 and r['summary']['now']['unknown_weight']==1
assert r['summary']['now']['p90_ready_utc']=='2027-01-10T01:45:00Z'
unknown=copy.deepcopy(s)
unknown['visible']['away']=None
assert run(scenario=unknown)['reason']=='visibility_unknown'
gaps=copy.deepcopy(s)
gaps['visible']['away']=[['2027-01-10T01:30:00Z','2027-01-10T01:36:00Z'],['2027-01-10T01:40:00Z','2027-01-10T01:46:00Z']]
assert run(scenario=gaps)['usable_minutes']==12 and run(scenario=gaps)['success'] is False
bad=copy.deepcopy(o)
bad['outbound']=-1
try:
    run(option=bad)
    raise AssertionError('negative duration accepted')
except ValueError:
    pass
print('PASS baseline, delay, return, access, missing visibility, gaps, cutoff, fallback, weighted quantiles and invalid input')
