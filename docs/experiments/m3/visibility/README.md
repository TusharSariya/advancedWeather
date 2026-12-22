# Fog and general visibility eligibility (#374)

Evidence reviewed 2026-12-22 UTC. This offline policy experiment hands exclusions
and a failure trace to #356 (M3.2). It changes no shared contract or production UI.
The [#363 schema](../schema/README.md) can represent visibility and fog but does
not qualify a provider. The [#22 report](../../22-hrdps-fields/README.md) and
[retained extract](../../22-hrdps-fields/extract.json), acquired 2026-12-21, remain
the real metadata evidence; all additional conversion and rejection cases below
are synthetic. No forecast accuracy or observed fog claim follows.

## Field eligibility

The [ECCC variable table](https://raw.githubusercontent.com/ECCC-MSC/open-data/master/docs/assets/csv/HRDPS_Variables-List_en.csv)
was rechecked on 2026-12-22: rows 249–250 identify ice/liquid fog visibility at
2 m above ground in metres; row 234 identifies surface total cloud in percent.
This table supplies no resolution of the retained level discrepancy or 10000
cap semantics. Names establish diagnostic identity, not an algorithm threshold.

| Field | Definition and native unit | Level evidence | Cap / threshold evidence | Eligibility and conversion |
|---|---|---|---|---|
| VISLFG | Visibility through liquid fog, m | Provider 2 m AGL; retained GRIB `sfc`, scale 0/value 2 | Unresolved; 10000 may be capped, cannot assume exact distance | Quarantine with original identity and reason; no display conversion or fog flag |
| VISIFG | Visibility through ice fog, m | Same conflict | Unresolved | Separate quarantine; no merging with liquid or general visibility |
| General visibility | Synthetic explicitly defined distance, m | Synthetic level only; no real provider qualified | Synthetic 2500 is exact by fixture definition; real caps unverified | Synthetic 2500 / 1000 = 2.5 km; real eligibility requires independently verified definition, level and censoring |
| Fog flag | No qualified source/definition in these inputs | Unverified | No documented binary threshold | Withhold, including a proposed zero/one inferred from 10000 or a variable name |
| TCDC | Total cloud cover, % | Surface per table and #22 | Percent bounds 0–100; no fog threshold | Independently usable as total cloud after availability checks; never low cloud or success probability |

Preserve raw native values in diagnostic evidence; quarantined presentation
values remain null. Unknown is neither zero nor failure. Even resolving level
would leave cap and algorithm interpretation to verify. The provider technical
note linked by #22 remains follow-up evidence, not an algorithm verified here.

## Procedure and examples

Run from a clean repository checkout with Python 3 and IANA timezone data:

```sh
python3 -B docs/experiments/m3/visibility/check.py
git diff --check
```

[check.py](check.py) uses standard-library unittest, math, datetime and zoneinfo.
Observed on Python 3.15.2: five tests pass; whitespace check passes. No pip install
or network is needed. It reads the retained six #22 cells for St. John's
(47.56, -52.71) and Whitbourne (47.42, -53.55); no new spatial interpolation or
coverage validation is performed. Numeric provider mappings are inherited from
#22; ecCodes' unknown names/units are not treated as semantic evidence.

| Case | Expected and actual result |
|---|---|
| Synthetic general visibility 2500 m | 2.5 km; exact zero remains zero |
| Each retained VISLFG/VISIFG 10000 | Identity and raw value preserved; presentation null; `level conflict; cap and diagnostic interpretation unresolved` |
| Synthetic threshold 1000 guessed from a name or 10000 promoted to fog observation | Withheld; no binary outcome returned |
| Retained TCDC alongside quarantined fog | 100% total cloud remains eligible at the later receipt cutoff |
| Synthetic missing, negative, nonfinite, boolean or wrong-unit value | Null presentation, explicit reason |
| Synthetic absent or late complete receipt | Excluded from frozen cutoff |
| Synthetic validity 2026-12-22T01:00:00Z | Local date 2026-12-21 in America/St_Johns |

Failure trace: input `VISLFG`, raw 10000 m, proposed threshold 1000 ->
`status=withheld`, `value=null`, original field/raw/unit retained,
`reason=level conflict; cap and diagnostic interpretation unresolved`.
The test asserts this exclusion and separately checks TCDC. A hypothetical
`10000 -> fog=false -> clear sky` transformation therefore fails the policy.

Illustrative UI copy (not a deployed screen):

> General visibility: 2.5 km (synthetic example).
> Liquid-fog visibility (VISLFG): reading withheld. Source level metadata
> conflicts, and the distance limit and diagnostic interpretation remain
> unverified. Fog presence is unknown.
> Ice-fog visibility (VISIFG): reading withheld for the same unresolved reasons.
> Total cloud: 100% (retained forecast sample, not a current forecast).

Keep issue, release, complete receipt and validity separate using #363 and the
[availability rule](../../../decisions/0001-forecast-availability.md).
The synthetic timing test uses receipt 00:30Z, cutoff 01:00Z, validity 01:00Z;
it does not fabricate source issue/release from those instants. The retained
sample's 00Z run and 01Z validity are distinct from its approximately 18:19Z
receipt. Its test cutoff is 19Z solely to inspect semantics after receipt;
it is not evidence of a timely prediction. Unknown receipt cannot fall back to
run time or Last-Modified. Joins remain UTC; local dates are presentation only.

## Limits and resource accounting

No provider weather requests, new weather bytes, refresh schedule, cloud spend,
credentials or deployment. Public documentation review used one web open and
two find operations on the same official CSV; tool-reported transfer bytes are
unavailable (not claimed zero). Cost $0. The local rerun makes zero external
requests. Small code and this report are retained in Git indefinitely; raw
weather grids are not retained here. Historical #22 acquisition volume remains
3,641,665 bytes and is not charged to or repeated by this experiment.

Real general-visibility coverage, fog-flag definition, cap semantics, diagnostic
algorithm, level reconciliation, current-run readiness, real missing-cell
behaviour and forecast skill remain unverified. No threshold is recommended.
This narrow local policy helper is not an adapter or replacement for schema
validation. Integration must preserve all record, member and revision identities,
validate source/site/unit metadata and apply receipt gating independently to
each field before presenting an eligible reading. Clearing fog quarantine needs
new dated primary evidence and separately approved work.
