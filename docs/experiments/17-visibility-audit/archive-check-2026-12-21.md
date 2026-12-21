# Archive cross-check, 21 December 2026

Follow-up for #17, supporting #2 and #23. This uses retained public responses from the bounded read-only investigation on this date; creating this report made no further network requests. [Derived evidence](archive-check-2026-12-21.json) records query URLs and returned report times, with no bulk/raw payload. It leaves the [original audit](fresh-derived.json) and frozen baseline unchanged.

| ECCC missing UTC hour | NOAA AWC returned UTC hours | Finding |
|---|---|---|
| CYYT 2026-11-26 19:00 | Same day 17:00, 18:00, 20:00, 21:00 | Requested hour absent from response |
| CYQX 2026-11-23 05:00 | Same day 03:00, 04:00, 06:00, 07:00 | Requested hour absent from response |
| CYQX 2026-11-05 16:00 | Not queried | Unknown |

The successful requests used `/api/data/metar`, one ICAO identifier, JSON, four hours ending at 21:00 or 07:00 respectively. The CYYT retry returned 1,913 bytes after one HTTP 502. An exploratory two-hour CYYT query returned 997 bytes and adjacent earlier reports; it did not establish the later-hour gap. AWC's [API documentation](https://aviationweather.gov/data/api/) states a 30-day history, so November 5 was outside the documented window. [IEM's archive](https://mesonet.agron.iastate.edu/request/download.phtml?network=CA_NS_ASOS) is an alternative with limited QC, but its documentation endpoint failed to connect during this bounded check. No November 5 payload was obtained.

This corroborates absence in two archive services, not absence of a physical observation. NOAA and ECCC can share upstream aviation reports. Their agreement is not independent field validation. Neighboring visibility values are not copied into gaps. Response completeness for these bounded queries is not a claim about every aviation dissemination channel. Neither a missing row nor an unchecked archive means clear sky, fog, equipment failure or an unavailable observing target.

Retrieval date is known, but exact successful complete receipt was not captured. Returned provider `receiptTime` fields are not evidence of our historical system possession and are deliberately excluded from the derived fixture. These are retrospective archive checks only; no operational replay eligibility or historical publication timing is established.

## Official interpretation references

Checked on 21 December 2026:

- ECCC's [current conditions definition](https://www.canada.ca/en/environment-climate-change/services/weather-general-tools-resources/how-we-use-observation-site/understanding-current-conditions-on-website.html) expresses horizontal visibility in kilometres.
- [ECCC technical documentation](https://climate.weather.gc.ca/doc/Technical_Documentation.pdf), modified 19 August 2026, lists element 072 storage units of 0.1 km. Notes 7 and 40 discuss conversion and censoring: reports at 15 statute miles for manned stations or 9 for AWOS may mean greater actual visibility. The legacy conversion table differs from modern decimal conversion; no specific modern GeoMet cap or current airport observing mode is inferred here. Section 5 defines E as estimated and M as missing, with element-specific applicability. This does not resolve all GeoMet visibility and record flag semantics.
- Official composite metadata for [St. John's](https://climate.weather.gc.ca/climate_normals/results_1991_2020_e.html?climate_id=8403505&dispBack=0) and [Gander](https://climate.weather.gc.ca/climate_normals/results_1991_2020_e.html?climate_id=8401700&dispBack=0) shows element threads changing on 20 March 2012 from 8403506 to 8403505 and from 8401700 to 8401703. These are record-lineage examples, not a complete visibility instrument history. Gander Airport CS is separate. Instrument changes and 2026 observing mode remain unverified.

## Offline reproduction and handoff

Run `python3 -B docs/experiments/17-visibility-audit/archive_check.py`, then the existing `proof.py` in the same directory. The new check matches all three gap keys against merged evidence, verifies both bracketing archive responses and the unchecked case, and rejects empty, one-sided and contradictory evidence. It asserts that every gap's visibility and historical receipt stay unknown. These assertions test the retained representation; they do not revalidate live service contents.

For #23, the two airports remain candidates for horizontal labels only where an actual usable measurement exists. All three gap hours remain unknown. Ceiling, directional cloud, optical transparency, seeing, camera outcomes and telescope outcomes remain unmeasured by this audit. No coverage counts or calibrated probabilities change.
