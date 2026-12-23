# Terrain samples along the selected bearing

Refs #704, parent #691. Checked 2026-12-22. The adapter reads selected native DTM and DSM pixels at the pin and along a spherical true-bearing ray. It accepts already qualified local #470 records and a trusted batch projection from WGS84 to EPSG:3979. The retained test uses the existing query-only reader, which checks source rights, record expiry and parent digests, and uses PROJ with network access disabled.

## Retained evidence

Expected Whitbourne anchor heights were approximately 67.672 m ground and 69.508 m surface, from the later #470 integration. Actual values were 67.67196655273438 m and 69.50826263427734 m. Both came from HRDEM crop indices [200, 200] in CGVD2013. All 21 eastward positions through 1 km matched the existing geographic polygon lookup at each of two public anchors. The comparison checked both native heights, row and column, and exact native pixel bounds. A second Whitbourne pin 50 m east resolved its own cell [170, 240], with 68.31875610351562 m ground and 69.32185363769531 m surface. A pin 500 m east cleared both fine values, indices and bounds, with a separately labelled MRDEM fallback. Both moved-pin checks also passed at St. John's. The [retained trace](retained-trace.json) contains public anchor names, distances, crop-relative native indices and the selected scalar values. [#470 terrain acquisition and cache evidence](../../../m4/terrain/README.md)

NRCan HRDEM has 1 m native spacing in these windows and NRCan MRDEM has 30 m spacing. Position in the affine grid gives a half-open PixelIsArea lookup, with west and north included. A bounded projected position error that crosses a pixel edge withholds the sample. Detailed raster acquisition dates, ground and surface accuracy bounds for the selected pixels, and actual observer height are open. The retained replay used zero projected uncertainty to check the mathematical mapping of the published coordinates. This does not estimate device or horizontal datum accuracy.

## Bounds and handoff

Each sample has independent ground and surface masks, native indices and projected bounds. MRDEM may be presented separately when the fine crop is absent or outside the position. A fine void or uncertain pixel keeps its reason and cannot be filled by a coarse cell. The unresolved entries carry distances and reasons along the selected bearing. M5.5.1 can use compatible per-sample angles and these unresolved distances. M5.2.5 can map each band's masked or valid native sample into the point-evidence contract. Shared transport and inspector wiring remain with M5.2.5. [Point-evidence lookup](../lookup/README.md)

The optional angular intervals use caller-supplied vertical error bounds for the source bands and observer height. The sampled horizon interval takes the maximum of the lower and upper endpoints separately over the resolved positive-distance HRDEM samples. A fallback, void, unknown uncertainty or datum mismatch withholds the sampled horizon interval. Angles assume the nominal spherical sample distances and an airless model. Unsampled gaps, refraction, observer placement, current obstructions and physical accuracy remain unresolved, so clearance stays unknown. The real replay qualifies source pixels only and leaves angular bounds open.

An observer height must be orthometric CGVD2013 with an uncertainty bound, or a trusted adapter must supply a verified location-specific transformation to CGVD2013 and a total uncertainty. The real replay exercised no conversion grid. The fixture conversion is simulated and uses an injected operation. A constant GPS offset is excluded. Overture footprints and provider height attributes, including Microsoft ML estimates, are separate context. The terrain adapter uses source DTM and DSM values directly, avoiding duplicate structures and heights inferred from a land-cover class. [#529 buildings](../../../m4/ui/source-32/README.md), [#545 WorldCover](../../../m4/ui/source-48/README.md)

## Offline rerun

From the repository root, use the fixture suite without a cache. Set the flag for the retained check with the permitted #470 cache, Python 3 and locally installed cs2cs from PROJ. Required retained mode fails if records, parent evidence or the local projection are unavailable.

```sh
node --test poc/map/server/avalon/test_terrain_samples.mjs
TERRAIN_RETAINED=1 node --test poc/map/server/avalon/test_terrain_samples.mjs
git diff --check
```

The fixture-only run passed five tests with the retained test skipped. The retained run passed all six tests, including the full 42 native comparisons and both moved positions at each anchor. The synthetic cases exercise eastward bearing wrap, independent band masks, void suppression, crop exit with a coarse pixel, uncertain edge position, missing error bounds and an incompatible or unverified datum. The synthetic angular bounds validate arithmetic and suppression only. The checks used zero provider requests, zero downloaded provider bytes, zero production cache writes and $0 incremental spend.
