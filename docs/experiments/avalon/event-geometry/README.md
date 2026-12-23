# Avalon event geometry evidence

[#776](https://github.com/TusharSariya/advancedWeather/issues/776), part of
[#692](https://github.com/TusharSariya/advancedWeather/issues/692).

Open **More → Sky positions → Dated events**. Choose an event, observer and
evidence mode. **Use catalogue date** loads the matching example.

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

The shared geometry contract is `avalon-event-catalogue/v1`. Read
`GET /avalon/events` with `event`, `site`, `evidence`, `selected` and
`cutoff`, plus `setup` when supplied. The browser helper
`loadEventRecord` in `event_inspector.mjs` uses this call. Select one event,
one public site ID and one evidence mode. Use the dated request
separately from the forecast cursor. The server admits only named public town
anchors. The simulation evaluates availability with a fixed simulated read
time of 2027-01-10 21:15 UTC. Retained requests use actual read time and
provider expiry. Independent outlooks and upstream observations have
separate valid times and source cutoffs in the [#710 evidence](aurora/README.md).
The town inspection uses only the selected target edition. Fixture time,
timing uncertainty, synthetic orbital assumptions and illustrative site
heights do not establish measured accuracy.

[#694 Directional](https://github.com/TusharSariya/advancedWeather/issues/694)
and [#749 Trip](https://github.com/TusharSariya/advancedWeather/issues/749)
receive the same `geometry` payload as the inspector. Use the adapter's
coverage flags, separate reference positions from eligible readiness, and
preserve the occultation realization across both sites. Carry mathematical
horizon and illuminated intervals into later terrain, cloud, exposure and
trip checks at their native times. Keep those checks independent until they
have a verified common site, cutoff and usable window. Detection, calibrated forecast skill and actual trip outcomes remain unmeasured.

Qualified transit timings, eclipse contacts and limb data, a continuous
lunar altitude track, verified aurora driver and issue data or local optical
observations, a field catalogue edition, a radiant activity edition, a
dated comet orbit with reference ephemeris, an occultation shadow prediction
and an element set with validated propagation and illumination remain open.
The child reports document the individual measurements and fixture limits.

## Offline rerun

From the repository root with cached Python packages, installed Chrome and
Playwright Core:

```sh
export PYTHONPATH=poc/map/server
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m unittest poc.map.server.avalon.test_event_catalogue \
  poc.map.server.avalon.test_event_geometry poc.map.server.avalon.test_eclipse_geometry \
  poc.map.server.avalon.test_aurora_geometry poc.map.server.avalon.test_object_geometry \
  poc.map.server.avalon.test_brief_events -q
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
  --with numcodecs --with blosc2 --with eccodes --with google-crc32c \
  python -B -m poc.map.server.app --port 49776
# In another terminal
export BASE_URL=http://127.0.0.1:49776
export PLAYWRIGHT_MODULE=/path/to/existing/playwright-core/index.mjs
EXPECT_RETAINED_AURORA=1 node poc/map/server/avalon/test_event_inspector.mjs
EXPECT_RETAINED_MOON=1 node poc/map/server/avalon/test_sky_view.mjs
DIRECTION_RETAINED=1 node poc/map/server/avalon/test_direction_panel.mjs
git diff --check
```

After the relevant campaign expiry, omit the corresponding `EXPECT_RETAINED`
setting to exercise the explicit unavailable state. The eight catalogue
checks cover the shared loopback API, all eight event classes, retained zero
handling, late and wrong-site records and a superseded revision. Full Avalon
discovery ran 235 tests with five skipped. The new browser check passed at 1280×900 and 320×812 with 16 local catalogue requests
at each width, zero external attempts and the original forecast time held.
It exercised the two-town Jupiter switch, partial-only eclipse, five-second
occultation, both 700 km red arc alternatives, and the retained OVATION
intensity of zero. The existing Sky and directional browser checks passed at
both widths with retained Moon and directional evidence enabled. The initial
parallel run timed out waiting for the forecast control in the event check.
The event check passed when rerun by itself.
Provider requests, bytes downloaded, cache writes and incremental spend were
zero.
