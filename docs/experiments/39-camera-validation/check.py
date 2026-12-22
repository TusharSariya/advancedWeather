"""Run locally: python3 -B docs/experiments/39-camera-validation/check.py."""
import copy
import json
from prototype import ROOT, run, pair, project, label

out = run()
rows = {r['case']:r for r in out['results']}
assert abs(out['yaw_deg']-3) < 1e-9
assert out['calibration_residual_deg'] < 1e-9
assert rows['clear']['matches'] == 2
assert rows['cloud']['misses'] == 2
assert rows['disagreement']['matches'] == rows['disagreement']['misses'] == rows['disagreement']['false_detections'] == 1
assert {rows[n]['reason'] for n in ('masked','empty','offline')} == {'masked_horizon','empty_catalogue','offline'}
manifest=json.loads((ROOT.parent/'38-paired-camera-plan/manifest.json').read_text())
a,b=manifest[0]['records']
cutoff='2026-12-01T00:01:00Z'
assert pair(a,b,cutoff)=='identifiable'
for c in manifest:
    assert (pair(*c['records'],cutoff)=='identifiable') == (c['expected_pair']=='identifiable')
for change,reason in [({'clock_error_seconds':3},'clock_uncertain'),({'available_at':'2026-12-01T00:01:01Z'},'late_or_missing_receipt'),({'available_at':None},'late_or_missing_receipt'),({'utc_start':'2026-12-01T00:00:11Z','utc_end':'2026-12-01T00:00:21Z'},'no_overlap'),({'sector':{'azimuth_deg':[0,60],'altitude_deg':[25,65]}},'direction_or_site_mismatch')]:
    assert pair(a,dict(b,**change),cutoff)==reason
# Invalid uncertainty is excluded even when the other record has bad receipt.
for error in (None, float('nan'), float('inf'), -float('inf'), -0.1, '0.5', True):
    for receipt in (None, '2026-12-01T00:01:01Z', cutoff):
        assert pair(dict(a, available_at=receipt), dict(b, clock_error_seconds=error), cutoff) == 'quality_unknown'
missing_clock = dict(b)
del missing_clock['clock_error_seconds']
assert pair(a, missing_clock, cutoff) == 'quality_unknown'
missing_receipt = dict(b)
del missing_receipt['available_at']
assert pair(a, missing_receipt, cutoff) == 'late_or_missing_receipt'
for flag in ('lens_dew','saturation','moon_glare','daylight','partial_frame','obstruction'):
    assert label(dict(a,weather_flags=[flag]),[],[],3,2)['reason']==flag
assert label(dict(a,pointing_solution={'residual_deg':5}),[],[],3,2)['reason']=='orientation_uncertain'
f=json.loads((ROOT/'fixture.json').read_text())
assert project(f['stars'][0],'2026-12-01T00:00:10Z') != project(f['stars'][0],'2026-12-01T00:00:00Z')
assert a['visual_outcome']==a['telescope_outcome']=='unknown'
# Synthetic #35 linkage contains an opaque session reference, never coordinates.
linked={'session_id':'synthetic-session-1','pair_id':'synthetic-pair-1',
        'site_alias':a['site_alias'],'valid_start':a['utc_start'],
        'valid_end':a['utc_end'],'camera_aurora':'detected',
        'visual_outcome':'unknown','telescope_outcome':'unknown'}
assert linked['camera_aurora']=='detected' and linked['visual_outcome']=='unknown'
assert not any(k in linked for k in ('latitude','longitude','coordinates'))
print('PASS: projection, calibration, six labelled cases, five #38 cases, cutoff and quality negatives')
print(json.dumps(out,indent=2))
