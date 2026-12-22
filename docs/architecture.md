# Proposed architecture

Current release requirements follow [ADR 0002](decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

Start with one reproducible comparison of home and an inland site. Keep the data interfaces portable while the storage, compute and presentation choices are open.

```mermaid
flowchart TD
  A[Departure, target, equipment and deadline] --> B[Candidate routes and setup windows]
  C[Forecast snapshots available at decision time] --> D[Shared weather and delay scenarios]
  E[Terrain, obstacles and lights] --> F[Directional visibility]
  G[Target track and event timing] --> F
  D --> F
  D --> B
  F --> H[Evaluate each feasible observing window]
  B --> H
  H --> I[Compare drive, wait and stay home]
  J[Optional research observations and trip outcomes] --> K[Optional held-out evaluation and calibration]
  I --> K
  K --> L[Versioned calibration for future decisions]
```

## What is settled

[ADR 0001](decisions/0001-forecast-availability.md) records the existing decision-time constraint. [RFC 0001](rfc/0001-replay.md) proposes how to join the records below and test the resulting comparison. The proposed data model, simulation strategy and deployment choices remain reviewable against the [product requirements](prd/0001-observing-trip.md).

## Records that connect the components

| Record | Minimum content | Invariant |
|---|---|---|
| Decision | Decision instant, proposed departure, return deadline, origin reference, equipment, target, success rule | Keep the rule fixed when comparing sites. |
| Source snapshot | Provider and version, run, member, release, first seen, valid span, grid, units, quality flags, rights and content identifier | Replay only data available by the decision. Record unknown publication time explicitly. |
| Site | Position reference, vertical datum, observer height, horizon angle by true bearing, local lights, access source and age | Unknown obstruction or access remains visible. |
| Scenario | Model family, member, calibration version, weight, coherent weather through time, route delays and setup | Share conditions across sites. Keep each member's total weight when sampling unresolved variations. |
| Window | Ready time, departure from site, contact times, target track, obstruction and usable intervals | Enforce the return deadline and instrument needs. |
| Outcome | Decision and site IDs, observed interval, method, evidence quality, success, failure cause or unknown | Separate a blocked view from a missing observation and a failed camera. |

Use UTC for joins and preserve original time scales. Display Newfoundland times with `America/St_Johns`. Track units, coordinates and vertical references at every conversion.

## Probability and ranking

Evaluate the full success rule once per shared scenario and option. Sum the weights of successful scenarios and divide by total weight. Retain paired outcomes, including away-only and home-only successes. Score the joint trip, including failures to arrive in time. Report conditional visibility given arrival separately.

Treat the fraction as a model score until it has been calibrated against later observations. Optional research may calibrate on nights distinct from training and evaluation and test recommendations on held-out events. Provider record display does not depend on that work. Attach sample support, source age and a reason to abstain when evidence is insufficient. Keep exposure limits, travel budget and minimum acceptable improvement as explicit inputs.

## Failure handling

- A late satellite image cannot influence a decision already made. Keep its actual arrival time for the next replay.
- If the aurora outlook expires before setup, show the remaining uncertainty and plan a reassessment.
- If the elevation raster has a void, use a flagged fallback or mark the sightline uncertain.
- A road closure rules out that route. Missing gate information leaves access unconfirmed.
- If all options are unsupported, say which evidence is missing.

See the [first experiment](experiments/README.md), [source contracts](data-sources/README.md) and [open decisions](decisions/README.md).
