# Event-specific detection by observing mode

December 23, 2026 · [Issue #743](https://github.com/TusharSariya/advancedWeather/issues/743) · [v4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

## Offline replay

Run from the repository root in the map server's Python environment. The focused tests supply synthetic optics and geometry, use the merged event adapters and block socket connections. There were 10 passing detection tests. The controls used zero provider requests and no field measurements.

```sh
PYTHONPATH=poc/map/server python -B -m unittest poc.map.server.avalon.test_v4_detection -v
```

| Event contract | Fixture result and required inputs |
|---|---|
| Planet or transit | A qualified point and supported feature passed telescope detail. Shadow timing received after the cutoff, a different transit kind and missing numeric precision all remained unknown. A contact guard band requires declared numeric uncertainty alongside the transit adapter's provenance. Standalone planetary positions are limited to the existing Jupiter adapter. The positive replay fixture replaces its retained record reader. |
| Solar eclipse | Synthetic totality passed when the geometry covered the episode and the protection gate was satisfied by the fixture. Missing polar coverage withheld contacts and left detection unknown. Unsupported protection withheld the method evaluation. |
| Lunar eclipse | A selected partial-phase interval above the mathematical horizon passed. A below-horizon phase failed. Optical brightness evidence was required separately. |
| Aurora | A documented forecast and 110 km emission direction covered the first episode. Expiry before or during capture and a zero-lead Kp record left interval detection unknown. Each declared height is a separate hypothesis. |
| Meteor shower | A synthetic track with dated radiant support passed. A set with one pass and one unknown kept the two-track goal unknown. The adapter's ideal zenithal rate supplies context. |
| Comet | Separate coma and tail optics passed under the synthetic orbit. Missing qualified orbit support remained unknown. |
| Deep sky | A qualified field passed. The same scheduled frame inputs fed the accepted-frame count, which retained masked frames as unknown. |
| Occultation or satellite | Both occultation sites shared one displacement. The capture spanning both contact envelopes passed. Partial coverage of a contact envelope remained unknown. A site outside the synthetic shadow failed. An illuminated trail passed and a shadowed one failed between forecast frames. |

The optics control assigned slant depth ln 2 to the direct path and 0.9 to its descriptive provider cover field. A target radiance of 3 against background 5 gave visual contrast 0.3. A four-second camera exposure collected 20 target electrons and 60 total electrons. Repeating the smoke contribution did not increase the background. With 3 electrons of read noise, the synthetic SNR was 20/√69. A threshold of 3 failed. Removing seeing left telescope detail unknown while visual contrast still passed. Missing clearance, masked optics, out-of-episode contacts, overlapping optical rows and wrong site or scenario IDs were exercised separately.

## Trip replay interface

[Detection](../../../../../poc/map/server/avalon/v4_detection.py) evaluates a preselected, half-open UTC `Episode` on one site and realization. Pass the event's `EventSpec`, its typed goal, a visual, camera or telescope configuration, and one `Clearance` from [#742](../exposures/README.md). Run timing and trigger policy upstream before calling detection. The clearance must belong to the same path and full common event window. Its qualified margins cover such requirements as direction, limb or field clearance, access, dew and other equipment limits when critical. Supply the caller's established clearance bounds and masks. A #742 clearance contains timing and outcomes, so Trip must preserve its path ID alongside it. Where a #742 contact is specified, its supported point and coverage are enforced in the episode.

Each `ExposureSegment` supplies band-integrated signal and observer-level background qualified across its whole span for the named target and component. It also carries a [directional optical path and method inputs](../../../directional-visibility/methods/README.md) for the segment's timestamp. The caller must trace the relevant direction or field, qualify component radiometry and bound within-segment changes. Mathematical horizon and retained point samples alone do not support those intervals. Add segments at optical or geometry changes, or supply missing segments for unresolved spans. The method traces retain the bounds, masks and reasons. Camera SNR uses total charge as shot-noise variance plus a single read-noise variance, with conservative interval bounds. Thresholds and band are equipment assumptions. The solar protection field records a separate support decision for the declared equipment and episode.

Keep independent track or scheduled frame episodes distinct. `count_detections` accepts a positive count goal on disjoint episodes from the same site, realization, target, component and mode. It fails for an insufficient possible count only when the declared collection is complete. This is an accepted-frame count for a stack goal. It does not model the SNR of a coadd or overlapping track detections. A continuous-recording caller must use the [recording policy](../exposures/README.md) for candidate intervals and keep that choice separate from fixed or triggered exposures.

The fixture establishes the join and masking behavior. Real coverage, radiometry, local sky brightness, seeing, solar protection evidence, timing uncertainty and directional support still need qualified inputs for real events. The retained planet reference does not currently establish historical replay eligibility. The aurora gate requires a duration-supported forecast and cannot turn an instantaneous product into an interval. A synthetic pass is an outcome on its declared path. There is no measured local detection rate or forecast calibration.
