# Aurora support at setup completion (#386)

Evidence date: 2026-12-22. All cases are synthetic timing experiments, with no
observed forecast skill or verified local optical visibility. Python 3.15.2,
standard library and installed IANA timezone database. Requests 0, transferred
bytes 0, spend $0, no refresh schedule. Synthetic inputs and outputs are retained
in Git indefinitely; no provider payload or private trip record is retained.

Run from the repository root in a clean checkout:

```sh
python3 -B -m unittest poc.map.server.m3.aurora.test_aurora -v
python3 -B - <<'PY'
import json
from pathlib import Path
from poc.map.server.m3.aurora import evaluate
p = Path('docs/experiments/m3/aurora')
d = json.loads((p / 'synthetic.json').read_text())
actual = {c['name']: evaluate(c['record'], d['decisionUtc'], c['option']) for c in d['cases']}
assert actual == json.loads((p / 'actual.json').read_text())
print(json.dumps(actual, indent=2))
PY
git diff --check
```

Expected and actual: three test methods pass, covering all 11 named cases,
malformed timestamps, unsupported metadata, immutability and local date rollover.
[Inputs and expected results](synthetic.json) and [actual outputs](actual.json)
retain issue, complete receipt, target start/end, decision, readiness and signed
remaining lead. All calculations join UTC; localDate uses America/St_Johns.

| Case | Expected and actual result |
|---|---|
| Short interval, ready 21:30 | Supported within explicit 21:20–22:00 interval; remaining lead −10 min |
| Long trip, ready 23:10 | 70 minutes after 22:00 point target; no support |
| Short trip, ready 21:30, point at 22:00 | 30 minutes remain; no claim at setup instant |
| Exact point at 22:00 | Point support only, no duration claim |
| Zero-lead Kp, ready 21:30 or 21:00 | Contemporaneous activity only, no forecast arrival claim |
| Missing target | Unknown, no support |
| Late update received 21:29 | Excluded from 21:00 decision |
| End at 22:30, ready 22:30 | Expired; half-open interval excludes end |
| Solar-wind observation | Contemporaneous, no future coverage |
| Delayed STJ receipt | Excluded from 21:00 decision |

## Procedure and handoff

`poc/map/server/m3/aurora.evaluate(record, decision_utc, option)` returns one
option's timing evidence and recheck reason. Receipt must be complete and no
later than the cutoff; observed ≤ issue ≤ receipt. Missing or malformed times,
bad quality and unsupported modes fail closed. Forecast intervals are explicit
[start, end); a missing end is a point, never extended to a subsequent forecast.
Remaining lead is target start minus readiness, so negative lead can still be
supported inside an explicit interval. Kp fallback remains contemporaneous;
it cannot acquire positive lead or an interval. Optical visibility is always
unknown, including when timing support is true.

Inputs adapt the retained [#28 cases](../../28-aurora-lead/examples.json).
The 20-minute short and 120-minute long trips plus 10-minute setup reproduce
#28 readiness at 21:30 and 23:10. The explicit interval is an additional synthetic
case, not verified provider validity. [#33](../../33-trip-options/README.md)
supplies the option/readiness approach: resolve departure, travel, waiting,
parking, walking, setup and cooldown before passing setupCompleteUtc. Its
75-minute route fixture is not evidence for either illustrative trip duration.
The shared [#363 UTC/date helpers](../schema/README.md) are reused without a
contract change. No spatial check is performed, so neither town anchor is used
as an asserted source coverage point.

M3.6.4 can consume arrivalSupport, kind, remainingLeadMinutes and recheckReason
per option, preserving localVisibility=unknown separately for camera, visual
and telescope guidance. This module is not wired to the map. Upstream callers
must resolve access, return deadlines and the common comparison window; this
function checks only setup instant support, not a useful observing duration.
Real receipt histories, route times, provider interval semantics, freshness
limits for contemporaneous observations, spatial coverage, clouds, darkness,
terrain and equipment-specific calibration remain unverified. No timing result
is a probability, local visibility claim or recommendation to travel.
