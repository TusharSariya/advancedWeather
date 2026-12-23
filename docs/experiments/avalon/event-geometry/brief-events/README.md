# Occultations and illuminated passes between weather frames

[#712](https://github.com/TusharSariya/advancedWeather/issues/712), part of
[#692](https://github.com/TusharSariya/advancedWeather/issues/692).
Checked December 23, 2026 UTC with zero provider requests, downloaded bytes and incremental spend.

## Adapter contracts

Both adapters use the [dated geometry contract](../planets/README.md).
They require support for the requested event window, release by the cutoff
when known, complete receipt by the cutoff and a record that has yet to expire.
The UTC results keep event timing, source validity and availability separate.
The hourly times in the trace are weather context and never enter either solver.

The occultation adapter accepts one prediction for an event and exact
observer anchors in a common Cartesian shadow plane. The shadow centre
moves in the positive along-track direction at constant speed. Each
realization provides one along-track and one cross-track translation in
kilometres, applied to both observers. For each site, the translated
cross-track offset sets the chord through the circular shadow. The two
ends of that chord give ingress and egress from the common reference time
and speed. A site outside the model's circle remains a modeled geometric
result. Tangencies or intervals indistinguishable within twice the declared
contact uncertainty are unresolved. A per-site displacement mapping is
rejected. The full physical contact interval remains available if setup is
late, with a separate flag for full-interval usability.

The pass adapter accepts an already propagated, site- and target-matched
track with airless altitude and signed angular clearance from the adopted
shadow boundary. Positive solar clearance means illuminated under that
input model. The source must warrant piecewise-linear support at the
declared cadence and supply a numeric timing uncertainty within the
caller's tolerance. The samples bracket a single mathematical-horizon pass
and have one peak. Linear crossings determine rise and set. The peak
sample gives culmination at the stated support. Each positive illumination
interval is intersected with the rise-to-set interval. A setup-clipped
interval is returned separately. Null illumination indicates unresolved
support, while an empty list represents a fully resolved dark pass. Element
epoch is distinct from release and receipt. The caller-supplied element-age
limit applies through the end of the requested interval. An interval
starting before epoch or ending after that limit withholds pass timing and
returns the corresponding reason.

## Replay evidence

[The replay trace](trace.json) contains separate occultation and pass
results under `simulated`, plus stale and coarse cases and the unavailable
`retained` results. All numerical inputs are deterministic. The site names
refer to public illustrative town anchors. The 0.25-second shadow
uncertainty, 10-second pass support, one-second pass timing error and 24-hour
element-age limit are fixture assumptions.

| Expected | Observed |
| --- | --- |
| A five-second disappearance survives between 01:00 and 02:00 UTC | St. John's returned 01:21:03–01:21:08 UTC. Whitbourne returned 01:21:05.5–01:21:09.5 UTC using the same displacement. Changing that single displacement moved both midpoint times and changed both chord lengths. |
| Per-site displacement and coarse timing rejected | A conflicting mapping raised a validation error. Weather frames and a 60-second contact error withheld contacts. A physical modeled outside-shadow result comes only from qualified shadow inputs. |
| Illuminated intervals stay inside a complete pass | Rise 01:20:15, culmination 01:21:00, set 01:21:45 UTC. Illuminated support was 01:20:15–01:20:35 and 01:20:55–01:21:45 UTC. The stale fixture returned its element epoch and age-limit reason with no resolved times. |
| Keyboard operation on desktop and phone widths with external requests blocked | Chrome passed at 1280×900 and 320×812. Tab and Shift+Tab moved focus, Space and Enter switched observers and cases, and the forecast frames stayed fixed. St. John's ingress displayed as 21:51:03 on January 9 in America/St_Johns. Zero external requests were attempted. |

The [Gaia #540](../../../m4/ui/source-43/README.md),
[occultation #541](../../../m4/ui/source-44/README.md) and
[CelesTrak #542](../../../m4/ui/source-45/README.md) evidence reports
document synthetic examples and unavailable native data. Real Gaia epoch
propagation with uncertainty, a site-matched prediction edition with shadow
geometry and uncertainty, and an immutable element set with validated
propagation, age limits and illumination remain open. The fixture cannot
validate real occultation contacts, orbital propagation, terrain, sky
conditions, detection or forecast skill. The browser check runs against an
offline proof surface. Production hookup is tracked in
[#776](https://github.com/TusharSariya/advancedWeather/issues/776).

[M5.5](https://github.com/TusharSariya/advancedWeather/issues/694) receives
the dated contact and illumination windows, uncertainty and source gaps for
its terrain and weather checks. [M5.7](https://github.com/TusharSariya/advancedWeather/issues/696)
receives the same realization ID at both sites, both occultation contacts
and pass illumination after setup for comparison against travel and exposure
requirements. A clear weather frame supplies no contact-scale coverage.
Keep unknown geometry or weather distinct from a measured missed event.

## Offline rerun

From the repository root with cached Python packages and locally installed
Chrome and Playwright Core:

```sh
export PYTHONPATH=poc/map/server
uv run --offline --with fastapi==0.115.12 --with httpx python -B -m unittest \
  poc.map.server.avalon.test_brief_events poc.map.server.avalon.test_eclipse_geometry \
  poc.map.server.avalon.test_event_geometry -q
uv run --offline --with fastapi==0.115.12 python -B -m poc.map.server.avalon.test_brief_events --trace \
  | diff - docs/experiments/avalon/event-geometry/brief-events/trace.json
node poc/map/server/avalon/test_brief_events.mjs
python3 -B -m unittest discover -s tests -q
git diff --check
```

Set `PLAYWRIGHT_MODULE` to an existing Playwright Core `index.mjs` if
installed outside this checkout. The 21 adapter and regression tests, eight
repository tests, byte-for-byte trace comparison and both browser viewports
passed.
