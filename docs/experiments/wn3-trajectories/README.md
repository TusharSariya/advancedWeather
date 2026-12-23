# WeatherNext 3 paired-town replay verification

[#702](https://github.com/TusharSariya/advancedWeather/issues/702), verified locally on December 23, 2026 UTC. One retained synoptic run supports hourly comparison at St. John's and Whitbourne for leads +1 through +360 inclusive. Every hour contains the same 64 members and all eight native surface fields at both cells. The original [#460](https://github.com/TusharSariya/advancedWeather/issues/460) block comes from a different initialization and serves as a separate three-hour reference.

The operator authorized private reuse for the owner's personal experiment until the original per-input expiry. The checker required an explicit rights attestation for the expanded archive, checked the archive and database permissions, and rejected data at expiry. Originals were read-only. The single-value outage and repair used a mode-0600 copy in a temporary private directory, removed on exit. This evidence contains aggregate counts only. Raw values, source identifiers, coordinates, matched API payloads and browser captures stay private.

## Coverage matrix

Counts are member × hourly lead × field × cell. The fields are total, low, medium and high cloud fractions, 2 m temperature and dew point, and the two 10 m wind components. Centres use the native latitude and longitude axes. Valid times use UTC, with the browser also showing `America/St_Johns`.

| Pin and eligible cutoff | Leads | Expected | Present | Complete paired paths |
|---|---|---:|---:|---:|
| Original block at full receipt | +25–27 | 3,072 | 3,072 | 64 |
| Original block one microsecond before full receipt | +25–27 | 3,072 | 2,688 | 0 |
| Original at its replay start | +24 | 1,024 | 0 | 0 |
| Expanded 360-hour pin at full receipt | +1–360 | 368,640 | 368,640 | 64 |
| Expanded at the first band receipt across the next band boundary | +24–25 | 2,048 | 1,024 | 0 |
| Expanded 240-hour pin across its retained limit | +240–241 | 2,048 | 1,024 | 0 |
| Expanded 360-hour pin beyond the native horizon | +361 | 1,024 | 0 | 0 |
| Expanded at expiry in a cutoff check | +24–25 | 2,048 | 0 | 0 |

The original's +24 member values are unavailable even though a provider summary is retained. At the expanded first band receipt, +25 is late. On the 240-hour pin, every lead +241–360 remains unretained even after importing a separate 360-hour pin. The boundary check observed that gap at +241. Neither pin supports +361 or later. The full 15 days apply to the eligible two-cell surface selection in this one archived run. Coverage for other initializations, interim runs, the wider Avalon footprint and pressure fields remains open. Actual provider release time remains unknown. This is source and rendering verification. Forecast skill, trip outcomes and decision calibration remain unmeasured.

## Independent comparison and browser replay

- [#737 archive](https://github.com/TusharSariya/advancedWeather/issues/737) and [#761 SQLite import](expanded/README.md). Zstandard and Python `struct` independently read the axis values. A separate `struct` reader checked all 120 CRC32C index suffixes and selected ranges. Blosc2 decoded all 960 native payloads. Each value and mask matched the completed bands, SQLite and the in-process HTTP API. The comparison also checked native units, member and cell order, centres, readiness, receipt, expiry and UTC valid times at their applicable boundaries. The API carries cell IDs and valid times. Centre coordinates were compared at the band and SQLite boundary.
- [#700 original reader](reader/README.md). Blosc2 and `struct` reproduced the original native cells. All 3,072 values and masks matched the SQLite trajectory query. The focused HTTP test additionally checked 48 values for member 63 across both towns, three hours and eight fields.
- [#701 member replay](map/README.md). At desktop and phone sizes, Playwright verified keyboard pinning and time navigation, original retained values and the summary-only gap, then compared expanded member 63 at +24/+25 and every field at +360 with the independently verified API. It checked exact profile text, rounded marker values, native units, masks and UTC/local clock text. The browser blocked external requests. Both runs observed zero external attempts and zero page errors.
- **Simulated single loss and repair.** One total-cloud value at Whitbourne for member 63 at expanded lead +180 was masked in the copy. The full selection retained 368,639 values and exactly 63 complete paths. The original pin returned the identical masked result at its original cutoff after the repair. The repaired revision excluded the replacement band at the earlier cutoff with `late_parent`, then returned all 64 paths at the later receipt. A separately simulated browser mask cleared only the affected marker and displayed a mask reason in the profile.

## Transfer and replay cost

| Operation | Provider requests | Response-body bytes | Cost |
|---|---:|---:|---|
| [#699 modeled two-town synoptic acquisition](budget/README.md) | 1,218 | 1,922,154,976 | Published model uses request, egress and retrieval rates |
| [#737 actual two-town synoptic acquisition ledger](https://github.com/TusharSariya/advancedWeather/issues/737) | 1,217 GETs | 943,234,319 | USD 0.106 estimated, invoice pending |
| #702 cold local decode and warm offline reopen | 0 | 0 | USD 0 |
| #699 modeled interim two-town acquisition | 178 | 257,196,096 | Estimate only, no measured interim run |

The completed synoptic acquisition used one fewer request and about 49% of the modeled byte reserve. On the operator workstation, the independent cold local decode took about 6 seconds and a fresh SQLite connection repeated the full query and equality check in about 0.10 seconds. The warm check blocked archive reads. The SQL/API verifier blocked socket connections, confirmed both source database digests were unchanged, and checked that ledger file identity, size and write timestamps were unchanged. The earlier acquisition estimate has yet to be reconciled to billed charges.

## Offline rerun

Use an eligible private archive and the original and expanded SQLite files on the owner workstation. Set `WN3_ARCHIVE` and `WN3_BANDS` to the private #737 archive and completed bands directories. The runner uses locally available dependencies. The verified environment included Blosc2 4.18.0, NumCodecs 0.17.1 and Zstandard 0.24.0.

```sh
export PYTHONPATH=poc/map/server
uv run --offline --with fastapi==0.115.12 --with httpx --with numpy \
  --with numcodecs --with google-crc32c --with blosc2 \
  python -B -m m4.wn3.check_native --archive "$WN3_ARCHIVE" --bands "$WN3_BANDS" --rights-verified
AVALON_RETAINED_MEMBER_CHECK=1 uv run --offline --with fastapi==0.115.12 \
  --with httpx --with numpy --with numcodecs --with google-crc32c --with blosc2 \
  python -B -m unittest poc.map.server.avalon.test_member_replay \
  poc.map.server.avalon.test_integration poc.map.server.avalon.test_cell_profile \
  m4.wn3.test_expanded m4.wn3.test_trajectories -q
```

The focused suite passed all 18 tests. Expect 3,072 original matches, 368,640 expanded matches at both SQLite and HTTP, 64 complete paths on the eligible pins, 63 in the copy with the single loss, and zero provider traffic. Run the browser command from the [map handoff](map/README.md) against its loopback server. Expect both desktop and phone to pass. A rerun after expiry requires separately authorized unexpired inputs.

## Handoff

M5.6 can use the eligible two-town, eight-field and 64-member window through +360 from the full pin. Use the available portion of other pins with their own receipts and retain explicit gaps at uncovered leads. [#475](https://github.com/TusharSariya/advancedWeather/issues/475) still needs evidence for missing interim, repeat-run, broader spatial and pressure coverage where those selections are required. Shorter eligible selections remain available for comparison.
