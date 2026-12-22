# M3 clean replay and M4 handoff (#397)

Evidence date: 2026-12-22 UTC. This is a retained HRDPS forecast replay plus explicitly synthetic failure tests, not field observations, forecast skill or a positive trip recommendation. Data Source: Environment and Climate Change Canada. The tested input revision is `fa8c95e1e2c99b0594a95dfcf49cb972e5b3fa08`.

## Start and reproduce

Use the permitted store at `~/.advancedWeather/m3`, already acquired under #370. It is deliberately outside Git. Missing inputs stop this procedure; do not download replacements. Dependencies must already be cached: Python 3.14, uv, Node/npm, installed Chrome, and IANA `America/St_Johns` timezone data. [Capture](../capture/README.md), [package contract](../packages/README.md), [bundle](../bundle/README.md) and [rights](../intake/README.md) explain placement and reuse. No credentials or raw trip logs are needed.

From this repository root run:

```sh
python3 -B docs/experiments/m3/walkthrough/replay.py
```

[The runner](replay.py) archives HEAD into a fresh disposable directory, installs locked dependencies cache-only, tests drift and ledger, extracts real option evidence, checks #33, and serially starts owned production servers for #393, #394 and #395. It terminates only those servers and deletes its archive. Ports 49393–49395 must be free. The independent M2 suite changes only test port literals in that archive: 8000 → 48961 and 49303 → 48962, including the Vite proxy. Existing user servers are untouched. M2 checks use production and development servers as specified by their existing suite. Browser guards block non-loopback requests; this is not an OS firewall.

For interactive inspection after the cache-only setup in [selection](../selection/README.md), run `python3 -B poc/map/run.py --port 49393`. Open <http://127.0.0.1:49393/?forecast=1&offline=1>. Default M2 is <http://127.0.0.1:49393/?offline=1>. The optional <http://127.0.0.1:49393/?forecast=1> permits network basemap traffic and is **not** part of this offline procedure or authorization. Stop your own server with Ctrl-C.

## Trace the comparison

Forecast → keyboard time slider → Compare sites → Compare trip options. Map and both town cards share the selected native frame and generation. Read the four hours with arrow keys and return with Home. Compare all eight readings against [retained town/cell evidence](../demo/comparisons.json). These are cloud percentages, not probabilities of observing success.

| Valid UTC on December 23 | December 22 NST | St. John's cloud % | Whitbourne cloud % |
|---|---|---:|---:|
| 00:00 | 20:30 | 67.725 | 95.500 |
| 01:00 | 21:30 | 98.975 | 82.775 |
| 02:00 | 22:30 | 83.400 | 78.275 |
| 03:00 | 23:30 | 90.725 | 87.700 |

Run initialization is December 22 00:00Z; complete receipt and frozen cutoff are `2026-12-22T10:14:37.210127Z` (06:44:37.210127 NST). Actual issue/release are unknown. Do not substitute initialization for availability. The illustrative departure is 19:00 NST, return deadline 01:00 NST. Home and leave-now schedules include four instants; base wait excludes 20:30; Additional wait = 60 also excludes 21:30. Eligibility is not a continuous observing window. All three options abstain because access/clearance and full return-window forecast support are incomplete. [Options extraction and assumptions](../options/README.md) trace the values and exact December geometry.

## Failure and privacy disposition

The [fault matrix](../faults/README.md) supplies the full procedure: missing 01:00 frame (real API 404), stale generation, changed digest, revision conflict, wrong source, duplicate member, rights denial, transfer denial, unknown error, held late reads and null cells. Mutations are synthetic. Every failure clears old trip cards while independent site evidence remains; keyboard Re-read local trip evidence restores the same frozen selection. Null remains unknown. Late results cannot replace newer denial. No external retry is authorized. The runner executes this matrix on phone and desktop production views.

#37 privacy/failure-state follow-up is M4 #405. This replay contains public town anchors only, never raw trip logs, private coordinates or camera images. The fault test checks that a synthetic private-path marker does not reach visible error text. This is limited UI evidence, not a privacy audit or operational log-retention validation. #24 and #26 follow-ups remain M4 #403 and #404. Their unresolved requirements cannot be closed by this demo.

## Source-by-source capability boundary

| Track | Retained capability and outstanding M4 gate |
|---|---|
| HRDPS TCDC | One real deterministic run, four hourly native crops and eight town readings; no refresh, complete-cycle readiness or skill measurement. [Capture](../capture/README.md) |
| Fog/general visibility | VISLFG/VISIFG quarantined for level/cap semantics; no qualified real general visibility or fog flag. [Visibility](../visibility/README.md) |
| Satellite scans | Synthetic receipt/scan indexing and display only; real imagery/navigation unavailable. [Satellite](../satellite/README.md) |
| Cloud motion | Synthetic translated masks; no real motion verification or extrapolation. [Motion](../motion/README.md) |
| Ensemble summaries | Synthetic unit/denominator qualification; no qualified real probability feed. [Statistics](../statistics/README.md) |
| Member ensembles | Synthetic member identity/fallback; no acquired real member series or calibrated odds. [Ensemble](../ensemble/README.md) |
| Stations | Prior visibility archive audit, synthetic receipt separation; raw rows and historical availability absent. [Stations](../stations/README.md) |
| Terrain/horizon | Coarse retained evidence, unknown angular clearance at anchors; field/profile validation pending. [Horizon](../horizon/README.md) |
| Access | Synthetic permission cases cannot authorize towns; dated real access required. [Permission](../permission/README.md) |
| Lighting | Synthetic regional/lamp/horizon separation; no real directional brightness. [Lighting](../lighting/README.md) |
| Transparency/aerosol/seeing | Synthetic qualification only; no verified real optical feed or measured telescope performance. [Seeing](../seeing/README.md) |
| Aurora | Synthetic setup-time gating; no verified local optical visibility. [Aurora](../aurora/README.md) |
| Targets/ephemeris | Approximate dated Jupiter calculations; precision and terrain clearance unverified. [Trajectory](../trajectory/README.md) |
| Observing methods | Separate synthetic visual/camera/telescope guidance; no method-specific field outcomes. [Observing](../observing/README.md) |
| Basemap | Prior M2 geography evidence; offline replay disables tiles, does not renew live alignment evidence. [M2](../../m2-walkthrough/README.md) |

## Accounting and release gate

This replay makes zero external provider requests, transfers zero new provider bytes and spends $0; local HTTP response bytes are separate. No refresh schedule or new raw retention is introduced. [Ledger](../ledger/README.md) accounts for the original six requests, 12,167,342 bytes, $0 free-service basis and unknown full-session wall time. Six retained objects are 854,659 bytes; derived package/terms remain until explicit removal or rights change. Optional originals expire December 29; debug-log expiry is January 21, 2027 per the ledger. Temporary copies are removed; unmanaged backups are not audited.

A synthetic-only demo, replacement download, unverified expense or unsupported positive recommendation fails delivery. Passing local UI checks cannot close M3. M4 needs observed outcomes, baseline/sample counts, held-out dates and calibration before percentage success claims; real secondary coverage, permission, fine terrain, return-window support, human screen-reader testing and operational privacy remain open. New spending, deployment, source acquisition and milestone closure require separate owner authorization.

## Actual clean-checkout results

Completed `2026-12-22T10:50:53Z`; [redacted command/result evidence](results.txt). Node 26.5.0, npm 11.17.0, Python 3.14.3 server and Python 3.15.2 standard-library checks. Locked TypeScript 7.1.2, Vite 8.4.5 and Playwright 1.66.1; production builds passed with the existing large-chunk advisory.

- #392 audit passed: zero differences, eight town readings, late candidates excluded, zero socket attempts.
- #396 ledger synthetic rejection and real read-only store checks passed; #394 real extraction and #33 proof/integration passed.
- #393 production passed at 320 and 1280 px: all four times and both towns, keyboard navigation, selection preservation and late-response exit.
- #394 production passed at 320×720 and 1280×900: all three abstaining options, changed departure, keyboard re-read and disclosure visibility.
- #395 production passed at 320×900 and 1280×900: 144 trip requests and 32,988,539 parsed response bytes per width, zero external attempts, late-response and unknown-mask recovery. Those historical byte totals undercount completed responses because the initial collector had a response-collection race; retain them only as original-run evidence. The correction merged as `3de0eeb` in [PR #452](https://github.com/TusharSariya/advancedWeather/pull/452). The orchestrator independently verified the corrected production checks: **144 completed reads and 33,222,780 parsed response bytes per width**, with zero external attempts. These corrected totals supersede the initial byte accounting, exclude initial assets/site requests and are not compressed wire bytes. Transfer guards and external-attempt counts were unaffected. This correction is a separate verification, not a rerun of this worker’s complete initial clean-checkout procedure.
- M2 browser regression: 10 passed; adapter/conformance: 3 passed. The 19-frame synthetic scene remains separate from retained forecasts.

Relative links and whitespace checks passed. No CSV changed. Source capability rows summarize existing dated reports, not new tests of each secondary source. Browser rendering is checked by #393; this run does not independently repeat the earlier demo's pixel transfer-function validation or live basemap alignment. No raw package, raw server log or private filesystem path is committed.
