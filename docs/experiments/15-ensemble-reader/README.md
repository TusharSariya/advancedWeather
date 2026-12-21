# Offline member reader

Issue #15, parent #1. Experiment date: 2026-12-21 UTC. All values, coordinates on the coarse grid, release times and readiness flags are synthetic. No forecast skill is measured. This is an independent fixture permitted while #14 remains open; its [merged budget evidence](../14-weather-read-budget/README.md) supplies field names and the requirement to enumerate selected indices. This subset tests total/low cloud fraction (unit `1`, domain [0,1]) and 2 m temperature (K), not all eight proposed production fields.

[reader.py](reader.py) generates real local Zarr v3 stores using Zarr 3.1.5. Dimensions are named, with 64 member IDs, hourly leads 0..360 and three run slots: completed 360 h, newer completed 48 h, unprocessed future. The fixture formula encodes latitude/site, member and lead. Both longitude cells deliberately share values. Fill is NaN, separate from valid zero. Requested illustrative Newfoundland coordinates (47.56,-52.71) and (47.42,-53.55) map onto a deliberately coarse 2x2 grid; no spatial accuracy is claimed. Negative longitude normalizes modulo 360; nearest coordinates are retained separately. Equal-distance coordinate ties use first array index; test sites are not ties.

Newest eligible initialization wins, with index breaking duplicate-init ties. All requested valid times must be supplied by one processed run available at the decision, with release no later than availability. Unknown/conflicting availability is rejected. A short newer run cannot supply the 72 h case, so the older completed run is used. Unknown member coverage and summary/percentile products are rejected rather than transformed into trajectories. Joins use UTC and `valid = init + lead`; display consumers use America/St_Johns.

## Rerun

Use Python 3.13 in an isolated temporary environment. Installation downloads public SDK packages only; the experiment itself forbids socket connections and accesses local temporary files only.

```sh
python3.13 -m venv /tmp/aw15-reproduce
/tmp/aw15-reproduce/bin/pip install -r docs/experiments/15-ensemble-reader/requirements.txt
/tmp/aw15-reproduce/bin/python -B docs/experiments/15-ensemble-reader/check.py
```

[requirements.txt](requirements.txt) pins the observed SDK environment. [check.py](check.py) generates fixtures in a temporary directory and deletes them afterward. [example.json](example.json) is generated output restricted to samples 0 and 63; the full test retains all 64. Expected and observed: 1,152 identical keyed rows across reversed latitude and reversed array axes, both sites and every member; UTC date rollover; old-run selection for 72 h; newer-run selection for shorter coverage; unprocessed slot excluded; unavailable/incomplete horizons rejected; missing member rejected; all-NaN output marked missing; zero preserved; out-of-domain cloud rejected; full-run and over-budget requests rejected before payload reads. Socket connection count is zero.

The byte ceiling conservatively charges full decoded chunks on every selected site/lead/field read, including repeated decodes of the same chunk. A two-lead same-chunk case rejects a 5,000-byte limit. It does not claim a process RSS or encoded transfer bound. Local metadata is read before payload preflight; this is **not** acceptable as remote discovery. Requests over 72 selected hours are prohibited, including full-run extraction. Returned Python dictionaries and codec buffers are outside the decoded-chunk ceiling.

## Handoff and limitations

#23 and #35 can join `(provider, run, sample, valid, site, quantity)` and use `units`, `missing`, requested/selected coordinates, release and availability without inferring semantics. These are raw member values, never calibrated percentages or summary quantiles. Consumers must retain member identity across sites and time. No temporal interpolation, forecast blending or missing-member imputation is provided.

For #1: all evidence is local and synthetic. Real coordinate conventions, production codecs/shards, provider metadata and actual availability remain unverified. This fixture is unsharded with small chunks; production sharding/range amplification, generation pinning, request/cost reservations, remote full-object fallback rejection and actual peak RSS need a separately authorized pilot and #14 completion. This reader intentionally accepts only an existing local Path and synthetic member stores; it is not a cloud adapter or spending authorization. No API keys, private logs, images or restricted forecast data are included.
