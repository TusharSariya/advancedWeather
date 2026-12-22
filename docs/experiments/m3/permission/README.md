# Full-leg permission experiment (#382)

Evidence date: 2026-12-22. All inputs and results are synthetic, redacted
examples, not verified access or measured forecast skill. No external requests,
transferred bytes, cost, scheduled refresh or deployment. Fixtures are retained
in Git indefinitely. Python standard library and system IANA timezone data only.

Run from a clean repository checkout:

```sh
python3 -B -m unittest poc.map.server.m3.permission.test_permission -v
python3 --version
git diff --check
```

Expected and actual: all six test methods pass. The [fixture](synthetic.json)
opens 21:00–23:00 Newfoundland time on January 9, 2027. Arrival/setup begins
21:10 and complete exit is 22:50: accepted. Moving exit to 23:10 blocks.
A separately extended opening through 00:30 accepts exit at 00:10 on January 10.
Tests also cover missing permission, stale evidence, conflicting notices,
known closure, a gap during setup, late receipt, unknown receipt, invalid legs,
a missed return deadline and a town anchor without permission. These are
executable expected-result assertions, not field observations.

## API and procedure

`poc.map.server.m3.permission.evaluate_access(trip, records, cutoff_utc)` returns
a JSON-safe dictionary for the site drawer and paired timeline consumers.
The fixture defines the inputs. Required trip legs are contiguous, ordered,
positive-duration UTC intervals after the decision cutoff. Each leg explicitly
names required permission and physical segment IDs. Callers must supply the
entire trip including outbound, setup, observing, teardown and return travel;
the small fixture uses zero off-site travel and ends at the site exit.
`returnDeadlineUtc` is an independent home-arrival constraint on the final leg.
Missing deadline or required component remains unresolved.

Each record carries site, component kind, segment, issue, actual complete receipt,
effective interval, expiry, source timezone, status and exhaustive dated opening
intervals. Unknown or late receipt cannot affect a frozen decision. Expiry must
cover the complete leg; equality at exit is accepted. Effective coverage must
cover an open leg; an overlapping known closure can block. Unioned contiguous
opening intervals must cover every instant. Conflicting open/closed/unknown
claims are unresolved; stale claims hold rather than silently disappear.
Malformed intervals and duplicate IDs raise ValueError. No timezone is guessed;
all comparisons join UTC, and output labels use America/St_Johns. Source timezone
is retained and validated as IANA metadata, not used to reinterpret UTC.

Output includes overall `status`, separate `permission`, `physical` and
`returnConstraint` states (`accepted`, `blocked`, `unresolved`), plus per-leg
component reasons, evidence IDs and local labels. Any blocked dimension blocks
the option; otherwise an unresolved dimension holds it. A map pin has no
permission semantics. Preserve these dimensions and reasons in downstream UI;
access acceptance says nothing about target visibility or weather success.
The output's `synthetic: true` deliberately identifies this experimental API.
No shared schema or production map contract is changed.

## Limitations and handoff

Uses the proposed per-component and full-visit concepts from
[#32](../../32-access-evidence/README.md), the explicit travel legs from
[#33](../../33-trip-options/README.md), and separate receipt/validity semantics
from [#363](../schema/README.md). These concepts are mapped locally; this is not
a provider adapter or the meteorological source record schema.

No real permission, gate, parking, winter surface, route duration, ferry,
reservation or backup exit has been verified. Callers own completeness of required
segments and legs. Authority selection, explicit supersession, direction/vehicle
filtering and recurring local-time schedule expansion (including DST ambiguity)
remain upstream requirements. Records must already be scoped to the requested
vehicle and direction. Do not pass arbitrary provider notices as reconciled claims.
No automatic notice retrieval, calibration, safety guarantee or real-world
recommendation is implemented. Physical access is independent of legal permission.
