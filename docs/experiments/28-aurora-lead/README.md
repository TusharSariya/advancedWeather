# Aurora lead remaining at setup

Research for #28, supporting #8 and #29. Reviewed 2026-12-22. All records and results below are synthetic, not field observations, measured forecast skill or a trip recommendation. No data payloads were downloaded and no collection job was installed. Public documentation was read without billable provider operations.

## Result and decision table

At decision/departure 2027-01-10 21:00 UTC, an OVATION target of 22:00 is 60 minutes away. Ready time includes drive and setup. The example session lasts 60 minutes after setup; actual access, return and duration constraints must replace this assumption.

| Case | Ready UTC | Target minus ready | Classification | Coverage |
|---|---|---:|---|---|
| 20-minute drive + 10 setup | 21:30 | 30 minutes | usable instant | No continuous interval established |
| 120-minute drive + 10 setup | 23:10 | -70 minutes | expired | No arrival prediction |
| Current-Kp fallback targeting 21:00 | 21:30 | -30 minutes | expired | Zero source lead |
| Missing target or unknown mode | 21:30 | unknown or arithmetic only | unknown | No asserted predictive use |
| 22:00 target, session ends 21:30 | 21:00 | 60 minutes | future-only | Outside requested session |
| STJ hour ending 21:00, received 21:15 | n/a | n/a | unavailable at departure | Eligible context at 21:30 only |

“Usable” means timing-compatible context, never calibrated optical success. A target instant is usable only inside the half-open session [ready, end). It has no overlap duration. A documented source interval [start, end) permits overlap = max(0, min(source end, session end) - max(source start, ready)). An additional synthetic interval test checks this arithmetic; it is not a claim that OVATION has interval validity. Expired means entirely before readiness; future-only means starting at or after session end. Unknown includes unavailable, malformed, contradictory or incomplete metadata. Observations are screened for availability separately and do not become forecasts.

## Dated field mappings and evidence

Mappings reviewed 2026-12-22 against repository contracts and the linked primary documentation. This is a compact experimental projection of the [snapshot contract](../16-snapshot-time/README.md), not a replacement schema or a production parser. Retain its original TimeEvidence, payload identity, revision, publication, receipt event and manifest fields in an adapter. Null here means explicitly unknown; synthetic issue times do not establish native issue fields.

| Source | Native evidence to retain | Experimental mapping and uncertainty |
|---|---|---|
| [OVATION contract](../source-ovation/swpc/README.md) | `Observation Time`, `Forecast Time`, `Data Format`, coordinates | `observed`, `target`; target is an instant. Issue/public release separately evidenced or unknown; never copy observation time into issue. `received` is first complete local receipt. `mode` needs separate evidence, not an invented JSON flag. |
| [Solar-wind contract](../source-solar-wind/README.md) | Measurement time, spacecraft, components, units, source quality | `observed`; preserve separate sample times for magnetic and plasma data. Issue and receipt separately recorded. Missing quality or source provenance remains unknown; primary spacecraft can change. No deterministic propagation interval inferred here. |
| [STJ hourly documentation](https://www.spaceweather.gc.ca/data-donnee/geomag/indices/si-hrinfo-en.php) | Station, UT date/hour, HR/MHV/DBMAX and component units | Hour 01 denotes 00–01 UT; hour 24 ends next midnight. `observed` is interval end; retain start too in full schema. Values 9999/99999 become missing, never activity. Preserve provisional quality, separate issue and receipt. |
| [Three-day source review](../source-swpc-text/availability.md) | Product, issue header, forecast dates and UTC bins, observed versus forecast sections | Preserve actual bin boundaries and edition receipt. Broad regional context only. No copying a three-day horizon onto an oval. |

[NOAA OVATION guidance](https://www.swpc.noaa.gov/products/aurora-30-minute-forecast) describes 30–90 minute upstream lead and no lead when current Kp substitutes for unavailable/contaminated solar wind. The product links a latest JSON grid, but a mode field or synchronized issue time is not established here. Equal observation and target timestamps alone do not prove Kp mode. Unknown mode stays unknown. A positively targeted Kp record is contradictory and rejected by the fixture policy.

[NOAA solar-wind guidance](https://www.swpc.noaa.gov/products/real-time-solar-wind) warns about interruptions and describes selectable primary spacecraft. [NRCan's station list](https://www.spaceweather.gc.ca/service-pipeline/se-pip-psp-en.php) identifies STJ. Its hourly documentation describes provisional values computed within 15 minutes after each UT hour, not a guaranteed receipt SLA. Local magnetic disturbance does not measure visible aurora, camera detection or telescope outcomes.

## Replay and reassessment

[examples.json](examples.json) supplies immutable invented versions. At 21:00 the wind sample observed 20:55 and received 20:57 is available. The STJ hour ending 21:00 is not: its first receipt is 21:15. At 21:30 both are available, together with a new oval targeting 22:30 and received 21:29. That later oval leaves 60 minutes from the new decision, but cannot change the saved 21:00 manifest. A fresh download of the original oval retains its original target and first receipt; it never renews the lead.

The experiment requires known observation, issue and receipt with observation ≤ issue ≤ receipt ≤ cutoff and good/provisional quality. Missing issue is conservatively excluded, consistent with #16. Real products lacking issue evidence therefore remain a named integration blocker, even when arithmetic can be displayed. Production publication ordering and revision arbitration belong to [#16's proof](../16-snapshot-time/proof.py). Observation kinds must remain separate from forecast selection.

Example short-trip explanation: “At 21:00 UTC (17:30 Newfoundland), setup ends at 21:30 UTC (18:00). The map targets 22:00 UTC, 30 minutes after setup, and says nothing about uninterrupted coverage. Reassess at 21:30 UTC after parking, using a newly received forecast, cloud and sky evidence. Visible and photographic outcomes remain unknown.”

Example long-trip explanation: “Setup ends at 23:10 UTC (19:40 Newfoundland), 70 minutes after this map's target. It cannot support arrival conditions. The three-day outlook can identify broadly active nights or regional activity periods, not guarantee a display here. Reassess at 21:30 UTC only at a preplanned safe stop, and again at 23:10 UTC after setup; if no safe stop is available defer the intermediate check. Keep the original departure assessment.” These are proposed check times, not automatic polling or route instructions. No Kp-only travel recommendation follows.

## Reproduction and handoff

Run from the repository root:

```sh
python3 -B docs/experiments/28-aurora-lead/proof.py
git diff --check
```

Expected and observed: short = 60 decision minutes, 30 ready minutes, usable, null overlap; long = -70 ready minutes, expired, null overlap; all assertions pass. Checks include zero-lead fallback, missing target/receipt, unknown or absent mode/quality, missing required timestamps, malformed/non-UTC timestamps, bad quality, delayed STJ, late update isolation, future-only and actual interval overlap. The test deliberately never calls a provider.

For #29 and the interface, consume snapshot ID, availability exclusion, ready time, signed target offsets, validity kind, optional interval overlap, quality/mode evidence and reassessment time. Show unknown coverage explicitly and retain the original decision independently of later updates. For #8, this satisfies the supplied arithmetic and failure examples, not the combined field test. Native parsing, real receipt logs, operational mode identification, issue-time availability, complete historical coverage and locally measured optical skill remain pending. No provider is added or changed, so existing source inventory audit dates are preserved.
