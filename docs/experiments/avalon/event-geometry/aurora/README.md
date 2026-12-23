# Aurora guidance at setup and emission directions

[#710](https://github.com/TusharSariya/advancedWeather/issues/710), part of
[#692](https://github.com/TusharSariya/advancedWeather/issues/692) and the
[Avalon event geometry work](../README.md). Checked December 23, 2026 UTC.
Timing follows the [#28 readiness experiment](../../../28-aurora-lead/README.md).
The retained products come from [#468](../../../m4/aurora/README.md) and its
[#520 public-town display](../../../m4/ui/source-23/README.md).

## Readiness and directions

The adapter evaluates setup completion at the selected public observer site.
An exact target supports only that instant. An explicit interval includes its
start and excludes its end. A forecast must have a verified predictive driver,
issue time, good or provisional quality, and complete receipt by the decision
cutoff before its readiness mask can pass. Unknown driver or missing issue
leaves coverage unverified. Late receipts and expired cache editions are
excluded before revision selection. A known current-Kp fallback
can describe its own instant as contemporaneous. It never passes the forecast
mask. Geomagnetic outlook bins, upstream observations and local observations
are returned independently from the town forecast. Upstream magnetic and
plasma streams each retain their own active source, sample time, receipt and
native quality flags, including when their latest sample times differ.

The sky-view result carries the site, model revision, source observation and
forecast times, issue and complete receipt, setup time in UTC and
`America/St_Johns`, and the distinct 110, 200 and 230 km rays. Azimuth is
clockwise from true north. Geometry uses a spherical sea-level observer on a
6,371 km reference sphere, radial emission above the native cell centre and
no refraction. The public site record retains its original assumed height
and datum from [#708](../planets/README.md). That height is outside this
spherical model. The compass bins label directions. Their bounds give no
emission extent or angular uncertainty. The adapter leaves angular
uncertainty and local visibility unknown. An expired target's rays are
reference geometry and carry the same expired mask. Consumers should gate
forecast overlays on that mask.

## Simulated verification

| Expected | Observed |
| --- | --- |
| At 700 km surface distance, 200 km and 230 km emissions give 12.55° and 14.72° altitude | 12.55° and 14.72°. The 110 km ray gave 5.70°. |
| A 22:00 UTC point cannot cover 23:10 UTC setup | Expired, 70 minutes before setup. Local readiness displays 19:40 NST. An exact 22:00 setup passed the same fixture. |
| A revision received after 21:00 departure leaves the saved choice unchanged | The entire departure result matched with or without the new edition. A separate decision at 21:10 could use the revised target. |
| A documented interval stops at its upper endpoint and Kp fallback has no future lead | Both checks passed. An exact fallback observation instant was marked contemporaneous only. |
| Keyboard operation with external requests blocked | The focused simulation view passed at 1280×900 and 320×812. Tab, Enter and Space operated both disclosures. The departure and reassessment masks and three scenario labels rendered with zero external attempts. |

## Retained local replay

[Retained trace](retained.json) records dated comparison output derived from
validated campaign objects through immutable read-only SQLite. Only the two
public-town cells and bounded guidance summaries are included. The OVATION
record's source observation was 15:03 UTC, complete indexed receipt was
15:09:51.530908 UTC, and its exact target was 16:25 UTC on December 22, 2026.
Both native intensities remained zero. At exact-target readiness, both forecast
masks stayed unset because driver, issue and quality were unverified. These
are provider model values and reference geometry, with no detected aurora
or measured local clearance attached.

| Observer | Native longitude/latitude and intensity | True azimuth | Altitudes at 110, 200 and 230 km |
| --- | --- | --- | --- |
| St. John’s | 307° / 48°, 0 | 336.22° NW | 63.62°, 74.56°, 76.43° |
| Whitbourne | 306° / 47°, 0 | 216.21° SW | 61.83°, 73.39°, 75.40° |

At a separate 17:30 UTC cutoff, the magnetic stream's latest active sample
was 17:23 UTC and plasma's was 17:22 UTC. Both identified SOLAR1, with their
separate native flags preserved in the trace. The three-day bulletin and
27-day outlook supplied dated geomagnetic bins for 17:45 UTC. These inputs
arrived after the earlier 15:10 UTC town decision and were assessed separately.
No local optical observation was available at either site. No region-wide
coverage, measured forecast skill or detection estimate follows from these records.

## Offline rerun

From repository root with a locally cached Python environment and installed
Chrome and Playwright Core:

```sh
export PYTHONPATH=poc/map/server
uv run --offline --with fastapi==0.115.12 --with httpx python -B -m unittest \
  avalon.test_aurora_geometry avalon.test_event_geometry m4.aurora.test_aurora m4.aurora.test_guidance -v
python3 -B docs/experiments/28-aurora-lead/proof.py
uv run --offline --with fastapi==0.115.12 python -B -m avalon.test_aurora_geometry --retained
node poc/map/server/avalon/test_aurora_geometry.mjs
git diff --check
```

Set `PLAYWRIGHT_MODULE` to an installed Playwright Core `index.mjs` when
using a package outside this checkout. All 22 Python tests and the #28 proof
passed. The existing Avalon sky-position panel also passed its keyboard
regression at both widths with zero external attempts. Use the
[#708 loopback server and keyboard commands](../planets/README.md#offline-rerun)
to repeat that regression. The retained run outputs unavailable fields after cache expiry.
The frozen derived trace preserves the original results. Provider requests,
provider bytes transferred, cache writes and incremental cost were zero.

M5.5 can consume the three labelled rays and unknown angular uncertainty.
M5.8.2 can consume the dated receipt and exact setup masks. Production
Avalon aurora controls and end-to-end rendering remain open. The keyboard
check exercises a focused renderer of the adapter's simulated response.
Real driver and issuance evidence, real late revisions, local optical
observations, observed emission heights and terrain or atmospheric masks
remain open.
