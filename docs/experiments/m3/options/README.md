# Frozen forecast trip comparison (#394)

Local production replay checked 2026-12-22, no new acquisition or spending.
The Compare sites view exposes a collapsed Compare trip options disclosure.
It reads four native hourly area frames only when opened; the map and two site
cards retain independent selected-frame evidence. Additional wait (0 or 60 minutes)
changes the later option without changing the clock cutoff or receipt.

Illustrative #33 durations: home setup 15 min; away drive 75 + setup 15;
wait adds 15 min plus the selected delay. Common plan begins Dec 22 19:00 NST
(22:30Z) and ends Dec 23 01:00 NST (04:30Z). Packing is 10 min, away return
75 min. Home stops 00:50 NST; away stops 23:35 NST. Home/now include all four
native points in their schedules, base wait excludes 20:30, added 60 min also
excludes 21:30. These are schedule eligibility counts, not successful observations.
Access and local angular clearance are unknown; the return deadline is beyond
the retained forecast. Every option abstains. The approximate Jupiter geometry
has unverified precision and does not establish terrain clearance. No interpolation,
continuous clear minutes, success odds or measured forecast skill is claimed.

## Reproduction

Use the [published cache-only dependency setup](../demo/README.md#reproduce-offline), then from root:

```sh
poc/map/server/.venv/bin/python -m docs.experiments.m3.options.extract
npm run build --prefix poc/map/web
python3 -B poc/map/run.py --port 49394
# separate terminal
node poc/map/web/src/extensions/m3-options/check.mjs
python3 -B docs/experiments/33-trip-options/proof.py
python3 -B docs/experiments/33-trip-options/integration.py
```

Extraction reads the retained #370 package manifest through the read-only API
reader, pins original frame digests and recomputes #387 geometry at each exact
December instant. It requires that external local package; a clean checkout
without it cannot claim a real replay. No raw forecasts or private paths are
committed. Evidence sources: [capture](../capture/README.md),
[terrain](../horizon/result.json), [permission](../permission/synthetic.json),
[trajectory](../trajectory/README.md). Synthetic permission never authorizes town anchors.

Production Chrome checks passed at 320×720 and 1280×900 pixels, including delay,
keyboard re-read, two original site cards and page overflow. M1 proof and
integration pass independently. Python 3.14.3, TypeScript 7.1.2, Vite 8.4.5,
Playwright 1.66.1. Reads: four loopback area requests per explicit read, no retry
or refresh timer; delay also rereads four frames. Bytes vary with local JSON;
not measured. No provider requests, $0 external spend; no new raw retention.

## Downstream #395 fault interface

Intercept the four `/api/extensions/v1/m3_packages/{id}/area` requests after
opening the trip disclosure. Return `{ "error": { "code": "STALE" } }` to
simulate unsupported provider faults. Allowlisted codes: STALE, DIGEST_MISMATCH,
REVISION_CONFLICT, DUPLICATE_MEMBER, RIGHTS_DENIED, TRANSFER_DENIED, PENDING,
UNAVAILABLE. Unknown errors become a safe unavailable notice, never raw text.
These injected responses are synthetic test inputs, not actual provider events.
Pending promises also leave an explicit reading status. The trip result clears
before a read and serial tokens ignore late responses after retry or exit.

Real responses are checked for pinned package/run/source/member/grid/field,
receipt/cutoff/generation/time/revision, original digest, correct town indices,
unique cell indices and finite cloud values in range (null stays unknown).
Duplicate cells are unavailable; DUPLICATE_MEMBER is an explicit synthetic error
because this endpoint represents one deterministic member. Recovery uses the
keyboard-accessible `Re-read local trip evidence` button. Option sections expose
`data-trip-option`; `.m3-selection article` remains reserved for #393 site cards.
No fault can produce a recommendation. Comprehensive injected-fault evidence
is downstream #395, not claimed by this check.

Visibility correction: the disclosure summary reserves 70 px above its scroll
position so the sticky explorer selector cannot cover it. Production checks at
320×720 and 1280×900 assert that the summary lies below that selector, that its
center passes `elementFromPoint` hit testing, and that a raw pointer click at
that center closes the disclosure without Playwright auto-scrolling. Both pass.
