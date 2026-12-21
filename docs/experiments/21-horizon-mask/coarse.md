# Coarse terrain and Jupiter geometry

Checked 2026-12-21. This comparison joins computed terrain profiles at the exact two demonstration coordinates to all 22 computed #18 Jupiter positions. It supplies geometry for the offline demonstration. Local obstruction, field validation and access remain unresolved. Panorama comparison is deferred and is no longer an M1 release gate under the owner's updated scope.

Run offline from the repository root with Python 3.9 or newer.

```sh
python3 -B docs/experiments/21-horizon-mask/coarse.py
python3 -B docs/experiments/21-horizon-mask/coarse_checks.py
```

The first command emits the deterministic [comparison](coarse-comparison.json). The second verifies exact site joins, missing bearings and heights, north wrapping, unsupported conventions and deterministic unknown-clearance outputs. Both run without network or dependencies. [Profiles](coarse-profiles.json) retain the original response, attribution, URL, receipt and checksum information. St. John's reuses #199's saved east profile at latitude 47.56, longitude -52.71. Whitbourne uses one new anonymous GET to PVGIS v5_3 at latitude 47.42, longitude -53.55. The western alternative from #199 is excluded.

Data and calculations are based on PVGIS, © European Union, Joint Research Centre. The [usage conditions](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis/general-information/usage-conditions-data-protection_en) allow free use. The [#199 report](../horizon-source-comparison/README.md) records documentation and the approximate 90 m terrain resolution. The versioned service supplies 49 rows with a duplicated north endpoint and 48 distinct 7.5-degree bearings. Its underlying terrain edition, vertical datum and refraction treatment are unreported. No accuracy bounds are inferred.

PVGIS azimuth is converted with `(A + 180) % 360` to true north clockwise. Each target azimuth receives the adjacent circular sample pair, their two elevations, a linear interpolated terrain angle and target-centre minus interpolated terrain angle. The sample pair is a computational bracket, not an uncertainty interval or an upper bound on intervening terrain. A narrow ridge can lie between samples. These are sampled instants, with no claim about the entire interval between target samples. Target disk clearance is not evaluated.

The #18 positions use AIRLESS topocentric angles and assumed observer height of 50 m above the reference ellipsoid. PVGIS reports ground elevations of 1 m at St. John's and 67 m at Whitbourne, with no reported vertical datum or tripod-height adjustment. These heights cannot be directly subtracted or substituted into #18. The comparison therefore exposes `observer_height_compatibility=unverified` and always keeps `actual_clearance=unknown`. A positive numerical margin indicates only the relative values of the two supplied angular models.

The paired #20 centre at St. John's has valid 2020 CGVD2013 ground and surface values of 1.418614 m and 12.282443 m. Their difference is about 10.864 m, a local obstruction candidate with unknown identity. It is not added to the coarse profile, since the observation does not establish angular extent or the actual instrument position. Other #20 windows are independently masked. #20's western alternative is not Whitbourne. No matching local Whitbourne surface evidence is assigned, and no zero-obstruction assumption is made.

For #4 and #211, import `compare(record, track)` or consume `run()['rows']` from [coarse.py](coarse.py). Exact site identifiers and coordinates are required. Track rows preserve UTC and AIRLESS conventions from [#18](../18-jupiter-track/README.md). Consumers must preserve the unknown local-clearance and height-compatibility fields. Keep the existing synthetic mask as the explicitly simulated local-obstruction input for the offline replay. Terrain geometry here does not verify either demonstration site, access, weather or measured observing success.

The [panorama investigation](panorama.md) remains historical evidence of pending field validation. A future permitted street-view or other image source would require its own use-rights and calibration checks. No such retrieval was performed. #21/#4 closure now depends on the revised geometry acceptance and integration review, while M1 still requires its other release checks.
