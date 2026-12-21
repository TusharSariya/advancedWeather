# SWPC numerical file contract

Checked 2026-12-21. [NOAA product documentation](https://www.spaceweather.gov/products/aurora-30-minute-forecast) describes the numerical product and zero lead in Kp fallback. [SDK format notes](https://github.com/Tabrigos/swpc-kit/blob/main/docs/FONTI.md) describe native JSON. This is a selected research profile, with schema details awaiting provider confirmation.

GET https://services.swpc.noaa.gov/json/ovation_aurora_latest.json requires no documented parameters, request body or authentication. No required request headers are established. The global JSON uses Observation Time, Forecast Time, Data Format and coordinates. Each coordinate is a longitude, latitude, intensity triple. Degrees and 0–360 longitude require explicit normalization. Preserve native UTC strings before conversion. The four envelope keys are required in this profile, extra fields allowed. No publication, revision, member or fallback-mode field is guaranteed. Exact cadence, null handling and grid dimensions remain unverified.

[openapi.json](openapi.json) embeds [examples.json](examples.json) by operation, method and response status. The synthetic two-row grid is a reduced example. The 503 text is illustrative, actual error content may differ. Reject incomplete grids, invalid timestamps, HTML or partial JSON despite HTTP success. No pagination is established. Quotas, rights and archive guarantees remain unknown. Retained compatible data can serve only while useful at setup. Stop on 429 and defer transient retries to a later run.

[recipes.py](recipes.py) has an opt-in Client.ovation_aurora recipe and a local native reader. Typed SDK output differs from the spaced wire keys and tuple arrays. Confirm field preservation before adopting. The [landing report](../README.md) records SDK maintenance, MIT licence and cost assumptions. Neither SDK execution nor a provider request occurred. Import and default invocation perform no network calls.

Rendered maps have no numerical API specified here. No historical issue-time endpoint was verified. Local files use this envelope and separate receipt evidence. Those routes do not receive invented services.

With shared tools available from master, run `python -B scripts/source_contracts/validate.py docs/experiments/source-ovation/swpc`. The root proof tests native reading, missing envelope failure and default network refusal. Client HTTP caching headers are optional behavior, not required endpoint parameters.
