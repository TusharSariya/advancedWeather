# GHCNh and ISD source contracts

Research for #58, parent #50, checked 2026-12-21 UTC. No provider data requests or measured skill. The native specification was recovered by direct official documentation download. Use the independently documented ISD visibility slice for local format tests only.

| Route | Contract / evidence | Status |
|---|---|---|
| GHCNh PSV / Parquet | [Documented PSV contract](ghcnh-files/README.md) | v1.1.0 GET and native fields documented; live behavior untested |
| Full ISD archive | [Native file guide](isd-file/README.md), [examples](isd-file/examples.json), [local reader](isd-file/recipes.py) | Tested local visibility slice; no transport |
| Search/map/certified order | [Evidence and exclusions](ghcnh-files/README.md) | Discovery/document interfaces |
| Access Data v1 / CDO v2 | [API scope gap](ghcnh-files/README.md) | Product parity unverified; no API used |
| ISD Lite / daily summaries | [Original comparison](research.md) | Rejected for quality/time loss |
| Retained local snapshot | [Synthetic fixture](fixture.json), [proof](proof.py) | Cutoff, identity, quality and fallback tests |

Read [original research, field mapping, SDK matrix and costs](research.md) and [route inventory](routes.csv). Recommend standard Python local readers after native schema verification; rnoaa maintenance warning and pyarrow's decoder-only role remain relevant. No operational adapter is provided.

Run `python3 -B docs/experiments/source-ghcnh/proof.py` from the repository root. It runs original normalized policy cases and native ISD success/failure cases offline. The documented station/year download has an OpenAPI contract and named synthetic text examples. For future verified API folders, the reusable command on master is `python -B scripts/source_contracts/validate.py SERVICE_DIR`; pass the ghcnh-files folder to that validator. Current native cases are validated by the root proof without dependencies. Main remaining gaps: complete null semantics, real station lineage, issue/receipt policy, rights and transport behavior.

## Availability recommendation

Keep GHCNh for historical observation evaluation and exclude it from future forecasting. Full ISD is a conditional historical fallback. Read the [dated availability review](availability.md) and [route dispositions](dispositions.csv) for coverage, delivery gaps, pruning decisions and the synthetic two-site cutoff example. The root proof also runs [availability checks](availability_check.py) offline.
