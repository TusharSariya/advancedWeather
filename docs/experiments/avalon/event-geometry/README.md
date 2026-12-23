# Avalon event geometry evidence

[#776](https://github.com/TusharSariya/advancedWeather/issues/776), part of
[#692](https://github.com/TusharSariya/advancedWeather/issues/692).

The dated catalogue assembles the existing geometry adapters for public
illustrative observers in St. John’s and Whitbourne. It carries each adapter
result with its event class, site ID, selected UTC instant, decision cutoff,
optional setup time and evidence selection. It uses the bundled Horizons
reference for Jupiter and validated immutable reads for retained NOAA OVATION
model cells. Every other catalogue entry requires an explicitly selected
simulation until its source inputs qualify. The two eclipse variants share
one event class. The original Sky positions surface separately supports
retained Sun and Moon positions when the cache is eligible.

| Class | Evidence and expected catalogue result |
| --- | --- |
| Planet | [#708](planets/README.md) retained Jupiter at January 10 02:30 UTC shows 108.1° at St. John’s and 107.3° at Whitbourne. Both are January 9 at 23:00 in Newfoundland. Jupiter has no December 23 position or independent feature or shadow transit timings. |
| Eclipse | [#709](eclipses/README.md) simulated solar C2–C3 spans 120 seconds in St. John’s. Whitbourne is partial-only with C1 and C4. Simulated lunar totality in Whitbourne has a 23-second supported above-horizon intersection. An exact retained Moon position supplies context only. |
| Aurora | [#710](aurora/README.md) simulated 700 km directions give 12.55° at 200 km and 14.72° at 230 km. Setup at 23:10 UTC falls 70 minutes after the 22:00 edition. A later cutoff admits the new edition. Retained native zeros remain zero while forecast readiness is unverified. |
| Catalogue field, meteor radiant and comet | [#711](objects/README.md) simulated field extent is 1.2° by 0.6°. At the selected instant the radiant has moved to 21° RA. The comet retains its input epoch and gives different directions at the two towns. |
| Occultation and illuminated pass | [#712](brief-events/README.md) simulated occultation lasts five seconds in St. John’s and four seconds in Whitbourne under the same realization. The simulated St. John’s pass has two illuminated intervals of 20 and 50 seconds. Its site-specific track supplies no Whitbourne timing. |

## Shared record and handoff

The shared geometry contract is `avalon-event-catalogue/v1`. Select one
event, one public site ID and one evidence mode. Use the dated request
separately from the forecast cursor. The server admits only named public town
anchors. The simulation evaluates availability with a fixed simulated read
time of 2027-01-10 21:15 UTC. Retained requests use actual read time and
provider expiry. Fixture time, timing uncertainty, synthetic orbital
assumptions and illustrative site heights do not establish measured accuracy.

[#694 Directional](https://github.com/TusharSariya/advancedWeather/issues/694)
and [#749 Trip](https://github.com/TusharSariya/advancedWeather/issues/749)
receive the same `geometry` payload as the inspector. Use the adapter's
coverage flags, separate reference positions from eligible readiness, and
preserve the occultation realization across both sites. Carry mathematical
horizon and illuminated intervals into later terrain, cloud, exposure and
trip checks at their native times. Keep those checks independent until they
have a verified common site, cutoff and usable window. The catalogue does
not qualify detection or forecast skill.

Qualified transit timings, eclipse contacts and limb data, a continuous
lunar altitude track, verified aurora driver and issue data or local optical
observations, a field catalogue edition, a radiant activity edition, a
dated comet orbit with reference ephemeris, an occultation shadow prediction
and an element set with validated propagation and illumination remain open.
The child reports document the individual measurements and fixture limits.

## Offline rerun

From repository root with cached Python packages:

```sh
PYTHONPATH=poc/map/server uv run --offline --with fastapi==0.115.12 --with httpx \
  python -B -m unittest poc.map.server.avalon.test_event_catalogue -v
git diff --check
```

The seven combined catalogue checks cover all eight event classes, retained
zero handling, cutoff eligibility, an expired or wrong-site record, a
superseded edition and the distinct source gaps. Provider requests, bytes
downloaded, cache writes and incremental spend were zero.
