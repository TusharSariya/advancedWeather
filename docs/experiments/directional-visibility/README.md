# Directional observing replay

Refs #722, part of #694. Tested December 23, 2026 UTC. Avalon provides **Directional method replay** in **More → Sky positions** for Whitbourne and Jupiter, and in **Trip** when Whitbourne is the destination. Both views consume `avalon-directional-replay/v1` from the same local endpoint. The selector uses fixed evidence dates. The map forecast clock and Trip's planning window keep their own dates. A point, destination, model, or target change clears the prior result. Replay requests carry the scenario token. Device fixes and Trip origin coordinates stay in the page.

## January 9 simulation

The [fixture](synthetic-replay.json) places the [#719 spherical cell geometry](rays/README.md) at the illustrative Whitbourne anchor, with an empty overhead column, the 1,000–2,000 m low bank, and a clear synthetic terrain sector from 0° to 1°. The bank's 1,000 km⁻¹ extinction is assigned for this opaque control. At the lower direction about 1,011.347 slant metres cross the bank, for optical depth about 1,011.347 and floating-point direct transmission zero. The later direction passes above it. The overhead transmission is 1 at both instants.

| Newfoundland time | UTC | Airless altitude | Expected visual / camera / telescope | Actual visual / camera / telescope |
| --- | --- | ---: | --- | --- |
| Jan 9 20:30 | Jan 10 00:00 | 8.4° | Fail / fail / fail | Fail / fail / fail, opaque sightline |
| Jan 9 22:00 | Jan 10 01:30 | 23.6° | Pass / unknown / unknown | Pass at contrast 0.6 / missing continuity / missing seeing |
| Jan 9 20:30, masked bank | Jan 10 00:00 | 8.4° | Unknown / unknown / unknown | Unknown for all three, bank cell masked |
| Jan 9 20:30, completed after cutoff | Jan 10 00:00 | 8.4° | Unknown / unknown / unknown | Unknown for all three, weather after cutoff |

The synthetic camera control declares support for the first two seconds and explicitly leaves the next two seconds missing. Known opacity during the first segment disqualifies the exposure. The synthetic visual calculation uses a target excess radiance of 3 against a local background radiance of 5 W m⁻² sr⁻¹ in the same test band. The late case retains the source receipt and moves complete receipt from 23:00Z to 23:45Z on January 9, beyond the 23:30Z cutoff. It withholds cloud occupancy and keeps support flags. With the bank masked, any ray crossing that native column retains the mask, including the later ray. Both controls leave directional transmission bounded by [0, 1] at the early instant.

## December 23 retained inspection

The retained replay option inspects December 23 at 02:30 Newfoundland time (06:00Z) using its own 01:00Z cutoff. See the [redacted #718 context trace](horizon/retained-trace.json). Independent native GRIB decoding from the immutable campaign SQLite database matched the API total-cloud values for the overhead cell and all 47 bearing intervals. The overhead cell was 2494042 with 62.35% deterministic HRDPS total cloud. The final interval ended at 100,000 surface metres. The desktop and phone views showed the overhead value, source, local time, direction, surface distance and provider units.

The source receipt preceded the projection receipt and the projection receipt preceded cutoff. The provider release remains unknown. The displayed Jupiter direction is the [December reference approximation](../m3/trajectory/README.md) with unverified precision. The qualified HRDPS record supplies context for the computed bearing. Method results are unknown because qualified replay position, terrain, layer heights, directional extinction, band-matched backgrounds, camera continuity and seeing are missing. No field measurements were used.

## Offline evidence

Run from the repository root. Set `DIRECTION_RETAINED=1` for the optional checks against the existing owner-local, unexpired, immutable campaign cache. The focused Python command ran 37 tests with 36 passing and one optional #701 native-cache test skipped. Omit the variable for fixture-only Python checks.

```sh
DIRECTION_RETAINED=1 uv run --offline --with fastapi --with httpx --with numpy --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c python -B -m unittest \
  poc.map.server.avalon.test_directional_replay poc.map.server.avalon.test_directional_profile \
  poc.map.server.avalon.test_observing_methods poc.map.server.avalon.test_path_extinction \
  poc.map.server.avalon.test_ray_geometry poc.map.server.avalon.test_event_geometry \
  poc.map.server.avalon.test_member_replay -v
```

With the existing local Chrome and Playwright installation, start the server and run the browser checks in another terminal.

```sh
uv run --offline --with fastapi --with httpx --with numpy --with uvicorn --with numcodecs --with blosc2 --with eccodes --with google-crc32c python -B -m poc.map.server.app --port 49722

export PLAYWRIGHT_MODULE="$PWD/../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs"
export BASE_URL=http://127.0.0.1:49722
DIRECTION_RETAINED=1 node poc/map/server/avalon/test_directional_replay.mjs
DIRECTION_RETAINED=1 node poc/map/server/avalon/test_direction_panel.mjs
node poc/map/server/avalon/test_sky_view.mjs
AVALON_TEST_URL="$BASE_URL" node poc/map/server/avalon/test_member_replay.mjs
```

The directional replay, #718 cloud comparison, sky positions and #701 member replay passed on desktop and phone. Browser requests outside the local app were blocked. The new replay made zero external requests and sent only the scenario token after setting a synthetic device fix as Trip origin.

## Trip handoff

For M5.7.1, each method record's key identifies the evidence snapshot, public site, target, UTC start and end, instrument and scenario. Visual and telescope use point instants. Camera uses its half-open exposure interval. The row carries true bearing, terrain bounds, zenith and target path support, transmission bounds, release and receipt information, and reason codes. Synthetic loss comes from the ordered slant intervals and has already been applied to the method checks. Use the same trace when combining downstream evidence to avoid counting that loss a second time. The retained total-cloud percentage stays in its own context field. These examples estimate neither probability nor forecast skill.

Real directional optical depth, terrain qualification, recalibrated background and detector parameters, seeing, continuous camera support and field validation remain open. Six-band effects, snowglow, turbulence and eclipse feedback are deferred.
