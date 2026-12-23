# Avalon selected location and retained coverage

Audit for [#673](https://github.com/TusharSariya/advancedWeather/issues/673) at baseline `5066bb9` after #671. Evidence comes from the offline Avalon server and checked-in adapters on December 22, 2026 Newfoundland time. The selection rules below are a proposed implementation contract. The audit establishes retained replay coverage only.

## Retained weather

The table uses the common frame at **2026-12-23 01:00 UTC** and samples the last indexed time for each field. Counts are unique indexed UTC instants at audit time, which can include candidates before the visible timeline starts. A timeline entry still requires frame qualification. The sampled timeline ran from December 21 at 22:00 UTC to January 6 at 00:00 UTC.

| Layer | HRDPS | WeatherNext 3 |
|---|---|---|
| Total cloud | H, 48 instants, deterministic % | W, 390 instants, provider mean % |
| Low cloud | Unavailable | W, 366 instants, provider mean % |
| Middle cloud | Unavailable | W, 366 instants, provider mean % |
| High cloud | Unavailable | W, 366 instants, provider mean % |
| Wind at 10 m | H, 48 instants, deterministic speed with direction where qualified | W, 390 instants, m/s, speed is the magnitude of the provider mean vector |
| Relative humidity at 2 m | H, 48 instants, deterministic % | W, 390 instants, derived %. Three native hours average member RH. Sampled range frames derive RH from provider mean temperature and dew point. Preserve the method at every instant. |
| Temperature at 2 m | H, 48 instants, deterministic K | W, 390 instants, K. Three native hours average 64 retained members. Sampled range frames are provider means. |
| Hourly precipitation | HP, 8 instants from Dec 22 23:00 to Dec 23 06:00 UTC, deterministic mm from differenced accumulations | W, 390 instants, provider ensemble mean hourly water equivalent in mm |

- **H** is an Avalon crop of the native HRDPS `hrdps-continental` rotated latitude-longitude grid (2540 × 1290 native, 0.0225° rotated spacing). The four supported instantaneous fields returned 4,096 indexed cells with corners and zero null values at the probe hour. Their geometry checksum prefix is `7a95e3445b06`. The projected polygons use arithmetic corner averages of adjacent centres. The sampled 18 UTC run indexes leads 1–48.
- **HP** uses the same native HRDPS index space from the 00 UTC run. It returned 4,096 cells and corners with zero nulls at the probe hour. It uses spherical corner averaging, so the polygons have a distinct checksum `dbb2691510b6`. Qualify the footprint version separately even though the sampled IDs and centres agree.
- **W** is the cropped WN3 `res_0p1` regular 0.1° product, with 26 × 21 centres from longitude −54.5 eastward and latitude 48.5 southward. Every probe frame had 546 ±0.05° cell footprints, including 105 null cells, with checksum `3c1c231d03cc`. A null within the envelope cannot supply a point value. The index here is local row-major, starting at 0. The sampled native-member and range products share geometry but have different provenance. Never compare a WN3 index with a native HRDPS index.

The polygons above are usable for the retained map's cell lookup. They represent the application's retained geometry and its derivation, with no validation against ground observations. `/timeline` labels the grid `avalon` for multiple geometries and can normalize different statistics to `mean`. `/frame` and decoder provenance provide the finer distinctions. The presence of a finite display value, a centre, a town alias, or a fallback rendering rectangle alone cannot qualify a footprint.

For **every weather row**, [the profile adapter](../../../poc/map/server/avalon/point_profile.py) emits only two slots per instant, St. John's then Whitbourne. Several slots come from full-frame cells, while `hr_point` decodes only two public-town indices for some older HRDPS surface and precipitation data. The [legacy adapter](../../../poc/map/server/avalon/legacy.py) also has an HRDPS town-area fallback with optional regional cells. Neither path establishes a full grid from two slots. Prefer qualified full-frame cells at the selected instant. A validated town-only product can supply its named preset with an explicit town-only status and provenance. HRDPS cloud levels beyond total have no frame or town values. Audit paths include [range cache](../../../poc/map/server/avalon/range_cache.py), [HRDPS projection](../../../poc/map/server/avalon/hr_full.py), [HRDPS precipitation](../../../poc/map/server/avalon/hr_precip.py), [WN3 native humidity and temperature](../../../poc/map/server/avalon/wn_humidity.py), and [WN3 precipitation](../../../poc/map/server/avalon/wn_precip.py).

### Point probes

Public presets use existing pin coordinates. The other coordinates are synthetic test locations. IDs were checked against corner polygons in the common frame for each available field.

| Probe (longitude, latitude) | H and HP | W |
|---|---:|---:|
| St. John's (−52.71, 47.56) | 2552475 | 252 |
| Whitbourne (−53.55, 47.42) | 2494042 | 295 and 296 share the edge. Proposed tie rule selects 295. |
| Interior (−53.34, 47.38) | 2504207 | 298 |
| Shared edge (−53.35, 47.38) | 2501667, interior | 297 and 298. Proposed tie rule selects 297. |
| Outside (−51.90, 47.50) | Outside | Outside |
| Mask (−54.50, 48.50) | Outside | 0, masked |

### Basemaps and consumers

Both basemaps served the same retained bounds, `[-54.140625, 46.55886030311718, -52.03125, 47.98992166741417]` in west, south, east, north order. `/map.json` returned 652 vector features with OpenStreetMap-derived attribution. The Sentinel-2 preview returned 2021 metadata and a PNG signature. Black ocean patches have no imagery. The [routes](../../../poc/map/server/avalon/routes.py) check file digests and manifest expiry. These assets provide geographic context and click projection. Weather containment follows each weather grid even when a basemap is missing or the marker is beyond its retained imagery.

| Consumer | Current input | Proposed selection behavior |
|---|---|---|
| Map and weather overlays | Two pins. Shading, arrows and numbers use frame cells. | Place the active marker at the exact selected position; show each active field's cell and status. Keep full regional overlays. Visual fallback rectangles convey no selected sample. Both basemaps use the same inverse map transform. |
| Selected readings and provenance | Town index and frame site aliases, with timeline candidate details while loading. | Use the selected-field result and its frame provenance. Indexed availability can indicate loading; the reading and its provenance publish together. |
| Profile, capture summary and scrubber | Two-slot town profiles keyed by model and field; UTC checked by index. | Join selected-field results for each exact UTC instant and retain line/bar gaps. Build the captured-layer summary from the same results. The scrubber changes time while preserving the selection. |
| Compare | St. John's and Whitbourne side by side on the same four UTC steps. | Use the active selection on one side and an explicitly labeled, independent public preset on the other. Preserve two distinct preset sides when a town is active. A comparison choice changes the primary selection only via an explicit select action. |
| Trip | Destination select rewrites the global two-town index; window uses retained conditions. | Destination uses the same active selection and UTC window. Keep unresolved access, visibility and travel evidence explicit and any recommendation withheld. |
| Future site or Explorer panels | Separate evidence and illustrative scenes. | A site-specific panel consumes the same selection with its own qualified footprint or clearly identified public preset record. Explorer illustrations keep their own labels and can never provide a missing Avalon sample. |

See [Avalon view](../../../poc/map/server/avalon/index.html) and [profile view](../../../poc/map/server/avalon/profile_ui.js).

## Proposed contract

**Selection.** A single immutable browser-memory record contains `origin` (`preset`, `map` or `device`), `coordinates` (finite WGS84 longitude, latitude in that order), `label` (public preset name or a local label), and a monotonically increasing session `revision`. A preset also carries `presetId` (`stjohns` or `whitbourne`). Store `accuracyM` and `fixTimeUtc` only when supplied and valid, with accuracy a nonnegative metre estimate and fix time an instant with offset. A device fix is a snapshot with its recorded time and accuracy. If the uncertainty spans a cell edge, communicate that uncertainty while using the selected coordinates for nominal cell lookup. Position age and source expiry are separate. Unknown accuracy stays unknown.

Commit a revision on deliberate selection or reset, and discard outstanding selection-bound results on revision change. A denied, unavailable, or pending location request leaves the committed selection intact and reports the acquisition status. Reset returns to the St. John's preset, clears custom coordinates, label, fix and derived samples, and invalidates pending geolocation and result callbacks. Reload starts at that preset. Layer changes, view switches, time scrubs and basemap switches keep the selection revision, but stale results from a prior field, frame or view request generation cannot be applied.

**Field and grid identity.** Each consumer joins on model, variable, level, statistic or member, method where derived, native grid, local crop and footprint version, run, revision and exact valid UTC. The cell key is the grid/footprint identity plus local cell ID. Keep units, source, quality and parent evidence attached. The table's H, HP and W names illustrate the distinct versions required. A pinned run or revision stays fixed during decision replay. Independent layers can use different grids or available runs when labeled, with no silent substitution across methods, levels, models or times.

**Containment and masks.** Use validated, ordered footprint corners in lon/lat and closed-boundary containment with a documented numerical tolerance. For a true shared edge take the smallest numeric cell ID among containing cells before checking values. Reject malformed polygons and incompatible geometry, including ambiguous overlaps away from shared boundaries. A missing relevant footprint blocks the value, even when a centre or town alias coincides. If completeness cannot be proved via an independently qualified grid geometry, withhold spatial results for that frame. A masked winner stays masked. Keep zero as a valid result. Basemap imagery, vector features and apparent color coverage never affect this decision.

**Time and expiry.** Normalize offsets to UTC instants before joins, then display in `America/St_Johns`. Keep initialization, publication or release, full receipt, required parent receipt times, valid instant and cache expiry distinct. Enforce the frozen decision cutoff against known release/publication, run and effective receipt, which is the latest required receipt. An unknown publication can be labeled unknown if qualified local receipt and required source identity establish availability. Missing receipt or required parent state blocks use. Recheck expiry on response and display/cache reuse, using the earliest required expiry and clearing the result when now reaches it. Precipitation joins on an exact one-hour interval ending at valid UTC. A capture viewed at today's cutoff for a past valid hour is a historical forecast viewed in hindsight. The current frame route cannot certify decision-time availability on its own.

**Result and gaps.** Return a tagged value with units, grid and cell ID, valid time and source evidence, or a tagged gap with the same request identity. Keep `unsupported_field`, `missing_frame`, `outside_coverage`, `missing_footprint`, `masked_cell`, `town_only`, `identity_mismatch`, `time_mismatch`, `invalid_interval`, `unqualified_source`, `after_cutoff`, and `expired` distinct. Drop superseded callbacks without painting a gap over newer data. A map tap at a town's coordinates remains a map selection and must pass spatial containment. Continue to show access and observation unknowns independently of weather gaps.

**Bounded local requests and privacy.** Use allowlisted local grid IDs and fixed, bounded groups of cell IDs per grid, with explicit limits on fields and UTC steps. The browser requests the same predefined Avalon group and displayed time window regardless of the exact selection, and resolves the winning ID locally. The current area-frame GET is sufficient for the single-hour map probe. A bounded profile/compare adapter can return a predefined grid slice with explicit UTC steps and identity. Keep selection payloads, exact coordinates, fix accuracy/time, labels, revision and selection-derived cell IDs out of URLs, payloads, logs, telemetry, storage and remote calls. No reverse geocoding or selected-location tile requests. The same policy applies to errors and diagnostics. Static attribution links carry no selection state.

## Compatibility and remaining gaps

[PRD 0001](../../prd/0001-observing-trip.md) requires same-window comparisons, explicit freshness and source uncertainty. [RFC 0001](../../rfc/0001-replay.md) requires a frozen cutoff and preserved member identity. The selection identifies where to join evidence. It does not implement access eligibility, the observer-height and bearing contract, a travel decision, or forecast calibration. Mean fields cannot reconstruct paired member outcomes. [ADR 0002](../../decisions/0002-provider-fidelity.md) still applies to downstream provider-to-display validation.

Current blockers include the town-only profile, the generic timeline grid and statistic keys, frame route fallback and incomplete provenance envelopes, and missing HRDPS low/middle/high cloud. Establish a canonical grid/footprint/version registry, explicit mask and source status, and enforceable cutoff/expiry metadata before general point results ship. The local audit sampled common, earlier and final times as applicable. It did not revalidate every record or expired legacy branch, and it used no device location, provider reads or field observations.

From the repository root, with the retained server already available on loopback for the first command:

```sh
python3 -B docs/experiments/673-point-selection/audit_local.py
python3 -B docs/experiments/673-point-selection/check_fixtures.py
git diff --check
```

The [synthetic fixtures](fixtures.json) exercise geometry, masks, identity, UTC, expiry, town-only fallback and response invalidation. They check the proposed contract and carry no retained values or private positions.
