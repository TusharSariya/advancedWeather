# IFS access comparison

Checked 2026-12-21 UTC for #60, parent #50 and consumers #23 and #35. Public documentation and synthetic examples. No provider requests, installation or spending.

Prefer ECMWF's Python ecmwf-opendata client for recent IFS member fields. Switch mirrors only after verifying the same model, cycle, grid, member and parameter. Preserve a local receipt archive for replay. Abstain when the requested member or availability evidence is absent.

## Routes and evidence

The [open-data page](https://www.ecmwf.int/en/forecasts/datasets/open-data) documents CC BY 4.0 with ECMWF attribution terms, free public access and separately charged delivery services. Its October 2026 update adds 0.1° IFS alongside 0.25°, with about two hours additional publication delay and separate surface/pressure files. It supplies a subset of the full catalogue. AIFS is a different family. These are documented capabilities, not measured latency or confirmed fields for our example.

The [client documentation](https://github.com/ecmwf/ecmwf-opendata) supports ECMWF, AWS, Azure and Google sources, index-based field selection, explicit date/time, ensemble number and resolution. Omitted dates can select latest data, so freeze them. Retrieval returns GRIB2 messages, not two point values. Geographic extraction follows local decoding. Bulk download may include unwanted fields. Exact compressed sizes, index completeness, retention window and mirror delay are unverified here. No current archive guarantee should be inferred.

For licensed historical access the [ECMWF archive client](https://github.com/ecmwf/ecmwf-api-client) exposes Web API retrieval with credentials and service-specific entitlement. Availability of the exact operational ensemble, area extraction, queue delay and delivery price require a separate entitlement check. A current archive result can verify a forecast value but cannot establish when our system possessed it.

## SDK choice and trace

| Route | Client and evidence | Coverage and limitation |
|---|---|---|
| Recent data and cloud mirrors | ECMWF Python ecmwf-opendata, Apache-2.0, [repository](https://github.com/ecmwf/ecmwf-opendata) and [package](https://pypi.org/project/ecmwf-opendata/) checked this date | Provider-maintained release history and current 0.1° documentation. Anonymous public retrieval. Exact installed version and remote behavior untested. Configure bounded retries. |
| Historical service | ECMWF Python ecmwf-api-client, Apache-2.0, repository above | Account credentials and access rights required. Archive client maintenance/release cadence needs confirmation before adoption. |
| Local decoding | ECMWF Python cfgrib with ecCodes, Apache-2.0, [documentation and release history](https://github.com/ecmwf/cfgrib) | Reads GRIB into xarray. Does not acquire data. Preserve selected GRIB keys and handle heterogeneous messages explicitly. |
| Generic cloud clients | No product-specific advantage established | Sources supported by the provider client cover the investigated mirror paths. No raw HTTP implementation proposed. |

Search covered provider product, both provider retrieval repositories, package registry and decoder repository. Community retrieval alternatives were not needed to fill a demonstrated gap. No installation test was performed.

Documented request pattern for a future authorized integration, not executed:

```python
from ecmwf.opendata import Client
client = Client(source="ecmwf", model="ifs", resol="0p25")
client.retrieve(date=20270109, time=18, stream="enfo", type="pf",
                number=7, step=6, param="msl", target="selected.grib2")
```

This six-hour reference targets midnight UTC. The separate 02:00 trip target needs documented available leads or a reviewed interpolation policy. Do not silently relabel it. MSL is a documented sample parameter, and does not establish cloud variable availability. Decode with cfgrib after checking GRIB reference time, step units, number, grid, parameter and units. Validate missing-value bitmap and complete messages. Log failed downloads, 429 responses and retries. The client retry mechanism cannot establish completeness or source availability by itself.

## Dry costs and tiers

One daily lookup for two sites, one member, one field and one lead requires an index plus R selected message ranges and B compressed bytes. Both sites share the same downloaded field. Thirty days require 30(1+R) requests and 30B bytes before retries. Seven retained days use 7B plus metadata. Local decode memory scales with the full grid, while the two returned values are only two numbers.

| Route/tier | Price and prerequisites checked this date | Budget interpretation |
|---|---|---|
| ECMWF anonymous open endpoint | No data access charge documented. Global concurrent connection limit is documented in client guidance | USD 0 provider access plus local bandwidth/storage/compute at unknown rates. No credit or monthly free allowance assumed. |
| AWS/Azure/Google mirror | Public distribution supported by client | Mirror billing-account requirements, quota/reset and egress terms unverified. Cost unknown until endpoint and deployment location checked. Same B and R baseline. |
| Registered historical/arranged delivery | Service entitlement and potentially service charges | Quote required. Request count can become one queued job plus polling and downloads. Scan size, returned bytes and price unknown. |
| Local retained files | Requires permitted source retention | No network requests on replay. 7B storage and decode cost at local rates. Self-hosting does not extend archive coverage. |

No trial credit is assumed. Unknown cost or terms block scheduled collection. Preserve attribution, licence URL and retrieval date with exports. Confirm delivery-specific contract and retention permissions before adoption.

## Mapping to #16

| Native evidence | Normalized field and gap |
|---|---|
| Centre/model, stream, type, number | Provider/product/member. Keep IFS and AIFS separate and deterministic/control/perturbed roles distinct |
| Reference date/time plus step and unit | Run and valid instant or interval. Preserve accumulation bounds where relevant |
| GRIB parameter ID, level, grid and units | Variable, grid and units. Record table edition and missing bitmap. Unknown datum remains unknown |
| Publication schedule | Expected release only. Actual publication unknown unless separately evidenced |
| Completed validated retrieval | Adapter-generated received UTC, including selected index and source route |
| File/content identity and correction | Snapshot/checksum and explicit revision evidence. Filename alone may not order corrections |
| Source licence and delivery agreement | Rights and retention. Unknown agreement cannot become unrestricted |

#16 requires revision ordering and issue semantics that the index alone may not establish. Shared member numbers across model families do not establish dependence. A mirror is another delivery of one field, with its own receipt time. Archive metadata without a receipt manifest is insufficient for operational replay.

## Reproduce and hand off

Run `python3 -B docs/experiments/source-ifs/proof.py`. [Fixture](fixture.json) and [route matrix](routes.csv) are synthetic and documentation-derived. Checks preserve member 7 and six-hour lead, collapse identical copies, reject a different family or deterministic product, exclude late and unknown receipts, and abstain on unsupported fallback. All passed on this date. CSV and whitespace checks passed.

#23 should verify actual field availability, decoder units and grid extraction. #35 needs immutable historical receipts and permitted payloads. SDK integration, real field coverage, mirror timing, compressed sizes, archive entitlement and exact costs remain open.

## Native service contracts

| Route | Native operations and examples |
|---|---|
| ECMWF recent files | [Open-data contract](open-data/README.md), standalone OpenAPI, bound examples and opt-in SDK recipe |
| AWS, Azure and Google copies | SDK abstractions described in the open-data contract. Individual host authentication and wire headers remain unverified |
| Historical service | [Archive protocol gap](archive/README.md), entitlement and native job lifecycle still require evidence |

The root proof also checks native index parsing, invalid byte ranges and offline recipe defaults. Body contracts use the shared validator on master, with a disposable environment as documented in scripts/source_contracts/README.md. Run python -B scripts/source_contracts/validate.py docs/experiments/source-ifs/open-data. For this older branch, extract those scripts from master outside the checkout. The validator checks illustrative bodies, not actual GRIB bytes or live availability.

## Availability extension

Keep IFS for member forecast context, with mirrors as fallbacks and MARS for historical evaluation. The [availability review](availability.md) resolves rolling versus longer archive claims and explains why the public time grid cannot directly supply the 02:00 example. The [route dispositions](dispositions.csv) preserve all existing routes. Run the existing proof command for the additional offline receipt and recommendation checks.
