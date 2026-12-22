# M3.8 combined integration (#362)

Evidence date: 2026-12-22 UTC. Tested production input revision
`bc9fdf0ab3ebdd82003544935372fee37b85eaf2`. This is a retained forecast replay,
not an observation, forecast-skill measurement or supported trip recommendation.
Data Source: Environment and Climate Change Canada.

## Child evidence and combined trace

| Child | Delivered evidence |
|---|---|
| #393 | [Shared map/site selection](../selection/README.md), four native hours and receipt identity |
| #394 | [Three schedules](../options/README.md), exact December geometry and explicit access gaps |
| #395 | [Degraded inputs](../faults/README.md), stale-card clearing and local recovery |
| #396 | [Capture ledger](../ledger/README.md), original acquisition and retention accounting |
| #397 | [Clean replay and M4 handoff](../walkthrough/README.md), source-by-source limitations |

Earlier integration evidence remains in [phase 1](../phase-1/README.md),
[phase 2](../phase-2/README.md), [phase 3](../phase-3/README.md),
[phase 4](../phase-4/README.md), [phase 5](../phase-5/README.md),
[phase 6](../phase-6/README.md) and [phase 7](../phase-7/README.md).

The combined replay opens `?offline=1&forecast=1`, selects the native hour,
compares both illustrative towns, then opens Compare trip options. At validity
2026-12-23T01:00:00Z (December 22 21:30 NST), St. John's native cell 2552475
shows 98.975% total cloud; Whitbourne cell 2494042 shows 82.775%.
[The retained native comparisons](../demo/comparisons.json) also preserve all
four hours. Run initialization is 2026-12-22T00:00:00Z; complete receipt and
frozen evidence cutoff are 2026-12-22T10:14:37.210127Z. Actual source issue and
publication times remain unknown. These percentages describe cloud cover,
not observing-success probability.

All schedules use the same 19:00 NST departure reference and 01:00 NST return
deadline. Home and leave-now admit all four retained instants; base wait excludes
20:30. Additional wait 60 excludes 21:30 too; reset to zero restores its schedule
eligibility. This does not establish continuous conditions between samples.
All three options abstain: access, local clearance and the complete return window
lack support. Removing the 01:00 support through an intercepted local API 404
clears old trip cards; keyboard re-read restores the same frozen evidence.
Independent site evidence remains distinct from failed trip evidence. The faults
are local simulations, while cloud values and package receipt are retained real
provider evidence. No source replacement or changed design decision is made.

## Reproduce and results

Run from the repository root:

```sh
python3 -B docs/experiments/m3/phase-8/proof.py
```

The runner requires the already permitted private store at `~/.advancedWeather/m3`,
Python 3.14, uv, Node/npm, installed Chrome and cached locked dependencies.
Missing inputs stop the run; no replacement capture is authorized. It archives
HEAD into an owned temporary checkout, installs cache-only, runs production
selection/options/fault checks serially on 49362, then the M2 regression on
48961/48962. It cleans its archive and terminates only its own servers. The
original store is read-only. Port and delay-reset adaptations occur only in that
archive; an upstream options hook change fails explicitly. Browser interception
denies non-loopback origins; this is not an OS network sandbox.

The [final independent run](results.txt) passed all checks (M2: 10 tests in
11.7 seconds; adapter/conformance: 3 tests). Production builds passed with the
existing large-chunk advisory. Relative links and whitespace checks passed; no
CSV changed. The run checks both 320 and 1280 pixel views, all four native hours
and both cells, delay and reset, removed evidence, stale cards, local recovery,
late-response exclusion, ledger rejection cases and real-store reconciliation.
[Phase 7](../phase-7/proof.py) additionally checks bundle replay and receipt cutoff.
The corresponding [M1 baseline](../../33-trip-options/README.md) passes its
18 synthetic checks and routing integration. The [M2 baseline](../../m2-walkthrough/README.md)
retains its 19 synthetic frames and passes 10 browser tests plus 3 adapter and
extension-conformance tests. These baseline simulations do not become field
observations by passing beside a real forecast.

The corrected fault suite records 144 completed local trip reads and 33,222,780
parsed response bytes per width, zero external attempts. These are local parsed
bodies, excluding assets/site requests, not compressed wire or acquisition bytes.
The older #397 initial response-byte total is superseded by the corrected #395
audit described in its report; this run uses that correction.

Original capture remains six requests, 12,167,342 response bytes and $0 on the
retained free-service basis. This replay adds zero provider requests/bytes and
$0 spend. Six retained objects occupy 854,659 bytes. Full capture wall time,
independent invoices and unmanaged backup retention remain unknown; the
[ledger](../ledger/README.md) preserves expiry rules and accounting limitations.
No raw payload, private location or server log is committed.

## Release boundary

The real provider trace satisfies the non-synthetic-only integration requirement,
but does not establish forecast accuracy. Secondary sources, fine terrain,
permissions, return-window support, real observer outcomes, held-out evaluation,
calibration, human screen-reader testing and operational privacy remain M4 gates.
The [M4 handoff](../walkthrough/README.md#source-by-source-capability-boundary)
separates retained capability from simulations and unavailable coverage.
No acquisition, deployment, publication, merge or epic closure is performed here.
