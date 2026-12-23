# M5.5.4 · Visual contrast, camera continuity and telescope detail

2026-12-23 · Offline experiment for [#721](https://github.com/TusharSariya/advancedWeather/issues/721). The [focused tests](../../../../poc/map/server/avalon/test_observing_methods.py) contain the synthetic fixtures. This run used no retained provider samples, field observations, external requests or paid resources.

The [method evaluators](../../../../poc/map/server/avalon/observing_methods.py) extend [#385](../../m3/seeing/README.md) and [#388](../../m3/observing/README.md)'s independent qualification of optical inputs. They consume [#720](../extinction/README.md)'s directional cloud transmission and preserve its slant-path segments, uncertainty bounds and masks. Each trace provides a site, UTC time and scenario, method status, limiting reason and supporting checks with units, bounds and limits. Point traces retain their original input. Camera traces retain the requested half-open exposure window and the supplied segments, including explicit missing samples. Wind in m/s, dew margin in °C and glare radiance remain individually inspectable.

## Declared tests

- Visual uses Weber contrast, the received target excess radiance divided by the positive local background radiance in the declared eye band. The target excess is multiplied by cloud transmission once.
- Camera checks a single uninterrupted exposure. Each half-open segment requires support for its full duration in the declared detector band, at the same site and scenario. The path's UTC timestamp identifies the segment start. Cadence is a declared maximum width for a supported segment. Sum received target electrons against a minimum signal and target-plus-background electrons against the equipment charge limit. Calibrated response converts the combined background radiance to electrons per second in the same measurement area. Cadence itself neither qualifies a snapshot for an interval nor fills gaps.
- Telescope checks its declared contrast and blur limits independently. Blur must be independently qualified in arcseconds for the same band. Raw indices and wind cannot supply blur. The fixture uses the declared maximum blur as the tolerance for detail on the chosen setup.

Every background is observer-level radiance integrated over the same declared band in W m⁻² sr⁻¹. Sum distinct compatible components before calculating contrast or converting to electron rate. Concordant records with the same contribution ID count once, including overlapping smoke records. A conflict, missing contribution or mismatched spectrum leaves the background unknown. Glare can contribute to the background under the same qualification. A known terrain obstruction or resolved transmission of zero fails the sightline. In this fixture the opaque slab has depth 1,000, making the computed transmission zero in floating-point arithmetic. A threshold straddled by the input bounds stays unknown. A supported disqualifying check can establish failure even when another criterion is unknown.

## Synthetic replay

The point sample is at 01:30:00 UTC on December 23 (22:00 on December 22 in America/St_Johns). Camera uses two two-second segments beginning at that same instant. Eye and detector use the same synthetic band for these controls.

| Case | Expected | Actual |
| --- | --- | --- |
| Opaque low bank, clear terrain | All three fail for the cloud path | Visual fail, camera fail, telescope fail, each with `opaque_cloud_path` |
| Backgrounds of 2 sky and 3 smoke with the smoke record repeated | 5 W m⁻² sr⁻¹ after deduplication | [5, 5] W m⁻² sr⁻¹ |
| Adequate contrast, second exposure segment unobserved and seeing unqualified | Visual pass, camera unknown, telescope unknown | Contrast 0.6 passes the 0.2 limit. Camera retains 01:30:02–01:30:04 UTC as missing. Telescope reports `blur_unknown`. |
| Resolved optical depth ln 2 and complete exposure | Half the direct target signal, preserved local background | Contrast 0.3, target 20 electrons, total 60 electrons. Camera passes. |
| Glare between 1 and 2 added to background 5 | Contrast straddles the 0.45 limit | Contrast [3/7, 1/2], visual unknown. Glare, wind and dew remain separately visible in the input trace. |
| Full transmission and complete exposure with charge limit 79 electrons | Camera fails the equipment limit | 80 electrons and `charge_outside_limit`. The same exposure passes at the inclusive limit of 80. |

Run from the repository root with Python 3.10 or newer. Expected and actual were 20 passing tests, comprising seven method, six extinction and seven ray checks.

```sh
python3 -B -m unittest poc.map.server.avalon.test_observing_methods poc.map.server.avalon.test_path_extinction poc.map.server.avalon.test_ray_geometry -v
git diff --check
```

## Handoff and open checks

M5.5.5 can call the three evaluators on its per-direction inputs and preserve each trace's masks, method and site/time/scenario identity. It must establish interval support separately for camera. For M5.7.3, the target contrast and target electron count already include the direct cloud extinction from #720 for the evaluated path. The opaque-path failure also represents that same cloud loss. Preserve those outcomes without applying a second effective-cloud weight for the same loss. The observer-level background is separate from target extinction. Provider fractional cover stays in the input trace without affecting these method calculations.

The input bands, radiance, thresholds, detector response, charge limit and interval support are synthetic. The simple detector count omits read noise, dark current and tracking or guiding failures. The telescope test has no model for optics, focus or achieved resolution. No spectra are interpolated. No nighttime optical-depth estimates or unqualified seeing feeds are consumed. Field checks for band-matched backgrounds and glare, nocturnal extinction and cadence, equipment limits and measured seeing remain open. Source timing, receipt and location eligibility must be established upstream for any real replay.
