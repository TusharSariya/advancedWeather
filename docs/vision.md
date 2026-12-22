# What makes a drive worthwhile?

Current release requirements follow [ADR 0002](decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

An observer chooses a target, equipment and success condition. Given their origin, departure time and return deadline, which accessible location gives them the best chance of success? Would waiting at home achieve the same goal?

A recommendation should explain when the observer will be ready, where to look, how much useful time remains, what could go wrong and what would change the decision. Show the gain over staying home alongside any site-specific probability.

## First comparison

[PRD 0001](prd/0001-observing-trip.md) turns this goal into acceptance cases and defines what remains out of scope. [RFC 0001](rfc/0001-replay.md) compares possible implementations. Changes to user-visible expectations belong in the PRD.

Compare a bright planet from two representative locations, one near St. John's and one inland. Use the [Jupiter example](research/README.md) for a reproducible geometry test. Keep the target, equipment and wall-clock deadline fixed. Charge each option its actual setup time. Consider departing later. Exclude inaccessible sites and keep unknown access visible.

1. A successful observation requires a chosen continuous interval of detectable views. A sharp planetary image has a separate quality test.
2. Capture the decision time and sources available then. A new forecast on the way creates a new decision.
3. Compare provider values at both sites with units, timestamps, masks and source identity. An unsupported value stays unavailable.
4. Replay the same comparison offline without another provider download. Optional studies may later record actual outcomes and forecast skill.

A release demonstrates faithful provider data and reproducible geometry. Whether a drive improves actual observing outcomes remains an optional research question.

## What changes by event

| Goal | Observation to preserve |
|---|---|
| Solar or lunar eclipse | Exact local phase or contact requested, clearance of the disk and continuity during that window |
| Moon or planet | Apparent altitude, angular detail resolved, seeing, optical setup and target direction |
| Aurora | Duration and direction of visual structure or a defined photographic detection |
| Deep sky | Useful accumulated exposures, sky background, target contrast and rejected frames |
| Meteor shower, comet or occultation | Count, detection threshold or timed disappearance with event uncertainty |

## Boundaries

The first deliverable is an offline comparison that can be replayed. A production deployment, paid collection schedule, permanent camera network and specific technology stack remain open choices. An observing forecast does not establish safe road conditions or permission to enter a site. Check official advisories and site access independently.

[Roadmap](roadmap.md) · [Research basis](research/README.md)
