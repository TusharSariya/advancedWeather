# Lighting sectors around the selected pin

Refs #706, parent #691. Offline replay on 2026-12-23 UTC at the public Whitbourne anchor. The [sector sampler](../../../../../poc/map/server/avalon/lighting_samples.mjs) returns separate daily Black Marble, monthly VCMCFG and annual VIIRS V22 summaries. Each summary carries the asset, edition, UTC product date, receipt, expiry and native units. A late receipt or expired crop returns no sectors. An unknown release stays null.

The retained run trusted the existing cache qualification and native decoding. It used the same native footprints and masks as [#471](../../../m4/lighting/README.md), [#530 daily](../../../m4/ui/source-33/README.md) and [#531 composites](../../../m4/ui/source-34/README.md). [#546 MODIS](../../../m4/ui/source-49/README.md) supplies conditional snow context.

## Area and snow rules

Each crop declares the cells it represents, including masked cells. Convex WGS84 footprints are projected relative to the nominal pin in a spherical Lambert azimuthal equal-area plane. The sampler intersects each footprint with true-bearing wedges and annuli scaled to spherical surface distances. Straight edges between projected native vertices approximate curved native boundaries. Every bin reports represented, eligible and missing area in square metres. Coverage is eligible area divided by represented area. Missing area is the masked or excluded portion of represented area. A finite bin also reports area beyond represented footprints separately. The open 10+ km band has an unknown exterior area. Empty bins have unknown means and coverage. The sampler expects nonoverlapping cells within each qualified crop and a local origin within 100 km of its input vertices.

Daily eligibility uses the original corrected radiance, usable source mask, quality code 0, confidently clear cloud bits, native snow flag 0 and retrieval age 0–254 days. The gap-filled estimate remains inspectable separately. Retrieval age, quality, cloud mask, snow flag and composite coverage accompany the contributing cell records. Composites require positive cloud-free coverage and carry no daily age.

MODIS corroboration requires equal UTC acquisition dates and one qualified MODIS footprint covering the entire radiance pixel. The strict test accepts usable NDSI, basic QA 0/1, algorithm flags 0 and an unambiguous classification. A confirmed snow conflict excludes the daily cell. A missing, partial, ambiguous, poor-quality or different-date MODIS match leaves the corroborated estimate unknown. Black Marble’s native-filtered estimate remains a separate source result when independent corroboration is absent. The sampler did not validate multi-pixel MODIS coverage or infer snow from composites.

## Synthetic results

| Expected | Observed |
| --- | --- |
| Areas 1 and 3 with radiances 2 and 6 yield a weighted mean of 5 | 5 in matching units |
| Masking the larger footprint yields 2 at one quarter coverage | Mean 2, coverage 0.25, missing area 3 m² |
| A footprint across north and the 1 m band boundary shares its area | A 90° wedge received π/4 m² inside the disk and 4 − π/4 m² outside |
| A valid MODIS footprint on another day cannot corroborate snow-free radiance | Unknown with reason `unmatched_date`; confirmed synthetic snow conflict withheld the daily sample |
| Late or expired crop contributes no area | Both returned empty summaries with their respective statuses |

## Retained Whitbourne results

The pin moved east across the native crop’s boundary from relative pixel `24/24` to `24/25`. Four quadrants partitioned the input grid. At both pins, the sum of all represented areas agreed with the native spherical crop area to better than 0.00001% in each product. The [retained trace](retained-trace.json) records the northeast 0–2 km sector before and after the move. Means are in nW/sr/cm². Fractions are area coverage within the crop.

| Product UTC date and edition | Expected and observed eligible cells of 2,401 | Mean at anchor → across boundary | Coverage at anchor → across boundary | Missing area at anchor → across boundary |
| --- | ---: | ---: | ---: | ---: |
| Daily VNP46A2 2026-01-01, 002 | 280 | 0.545343 → 0.545343 | 0.035401 → 0.045917 | 3,030,378 → 2,997,341 m² |
| Monthly 2026-04-01, VCMCFG | 2,080 | 1.658532 → 1.818149 | 0.643170 → 0.630761 | 1,121,016 → 1,160,000 m² |
| Annual 2024-01-01, V22 | 2,401 | 1.192467 → 1.364048 | 1 → 1 | 0 → 0 m² |

The retained MOD10A1 061 record from 2026-03-16 was available locally. The January 1 daily product returned `unmatched_date` for every cell, and the composites returned `composite_window`. The retained Whitbourne snow–radiance pair and corroborated means remained unknown. A qualified same-date real pair remains open.

## Rerun and handoff

From the repository root with Node and Python 3:

```sh
node --test poc/map/server/avalon/test_lighting_samples.mjs
LIGHTING_RETAINED=1 node --test poc/map/server/avalon/test_lighting_samples.mjs
git diff --check
```

Five synthetic tests passed and the retained check was skipped in fixture-only mode. All six passed with the permitted cache. Retained mode fails if the original records are unavailable at the actual cache clock. It uses SQLite’s immutable, read-only mode and the existing cache checks for rights, digest and expiry. The retained test prints public site name, relative indices and sector aggregates only. Zero provider requests, acquired bytes, cache writes and incremental spend.

M5.2.5 can call `sampleLightingSectors` with qualified independent daily and composite footprints, the current nominal pin, and the decision cutoff. It can present the products and their missing-area denominators alongside [#703 point evidence](../lookup/README.md). Shared transport, selection cancellation and inspector UI are integration work. Device position uncertainty, terrain propagation, ground observations and tonight’s glare or sky brightness remain open. The summaries preserve upward radiance units and apply no snow multiplier. Sky interpretation is tracked in [#7](https://github.com/TusharSariya/advancedWeather/issues/7).
