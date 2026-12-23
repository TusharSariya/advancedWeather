# Avalon WeatherNext member replay (#701)

The Avalon map and paired point profiles use the same pinned WeatherNext 3 response. A user chooses an original or expanded cache revision and sets a UTC decision cutoff before loading the replay. The clock presents valid hours in `America/St_Johns` and UTC. Member selection survives map inspection, time changes and switching between the selected member and the separately labelled local mean of all 64 members. A missing member masks the mean for that cell and hour.

## Handoff to #702

1. On the owner workstation open `/avalon?replay=members`, or choose **More → Member replay** from the Avalon map.
2. In **Retained snapshot**, choose **Original retained block** for the three-hour comparison and **Pin snapshot**. The supplied cutoff is the snapshot's latest eligible local receipt. Keep **Total cloud** and **Member 63** for the baseline.
3. At December 22, 21:30 Newfoundland time, compare the two map pins and paired profile row. The canonical native IDs are **4956673** for St. John’s and **4949464** for Whitbourne. The legacy Explorer crop indices are 252 and 295, respectively.
4. Tab to **Member forecast time** and press Right twice to reach 22:30 and 23:30. Home reaches 20:30 (December 23 at 00:00 UTC). The original member trace shows gaps at both towns at that hour even though a provider summary is retained.
5. Choose the expanded **360 leads** snapshot and pin it explicitly. Replay opens at the same reference hour. End on the scrubber reaches lead 360. The earlier 240-lead snapshot is a separate choice. Its range ends at lead 240, while a request beyond its retained bands returns a gap.
6. **Use my location** and map point picking resolve against the two paired cell footprints in browser memory. The paired profile request uses those cell IDs and the pin. Other locations display unavailable.

A masked value is shown as a gap with a reason in the table. The plotted path breaks at that hour. Its vertical extent uses the visible field's native value range across both traces, and the table lists exact native values. Map pins round values to six significant digits for readability. Cloud uses native fraction, temperature uses kelvin, and wind uses the provider's native component units.

## Offline verification

Run from the repository root with the cached dependencies and installed Chrome. The shell commands use an existing local Playwright installation. Use an already authorized unexpired copy of each retained cache.

```sh
export PYTHONPATH=poc/map/server
AVALON_RETAINED_MEMBER_CHECK=1 uv run --offline --with fastapi==0.115.12 \
  --with httpx --with numpy --with numcodecs --with google-crc32c --with blosc2 \
  python -B -m unittest poc.map.server.avalon.test_member_replay \
  poc.map.server.avalon.test_integration poc.map.server.avalon.test_cell_profile \
  m4.wn3.test_expanded m4.wn3.test_trajectories -q
uv run --offline --with fastapi==0.115.12 --with uvicorn==0.34.2 \
  --with numpy --with numcodecs --with google-crc32c --with blosc2 \
  python -B -m poc.map.server.app --port 49701
```

In another terminal from the repository root:

```sh
PLAYWRIGHT_MODULE="$HOME/Projects/advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs" \
  node poc/map/server/avalon/test_member_replay.mjs
```

| Evidence | Expected and observed on December 23, 2026 UTC |
|---|---|
| Retained original block | All 48 member 63 samples across the three hours, two towns and eight fields match direct native-array extraction. At the original summary-only hour, the retained Earth Engine mean is available and both native member readings are gaps. |
| Retained expanded cache | All 48 corresponding member 63 samples match the directly queried expanded index. The browser replay for total cloud has all 360 hours at both cells, including lead 360. The cache import and all-member coverage have their own [verification](../expanded/README.md). |
| Synthetic mask and guards | The API test masks Whitbourne without changing St. John’s and also masks an incomplete local mean. The browser substitutes one Whitbourne response cell at December 23, 02:00 UTC and checks the table and map without editing retained inputs. Expired data and nonlocal or coordinate-bearing requests fail closed. |
| Browser interaction | Desktop Chrome and a touch-enabled phone viewport both pass Enter to pin, Arrow Right to scrub, Home for the original gap and End for lead 360. The phone also taps the reference-hour button. A browser-supplied synthetic location near St. John’s resolves locally. No external request was observed and all such requests were blocked by the browser harness. |

The Python command passes 18 tests with the retained check enabled. The browser produces a pass line per viewport and keeps data and diagnostic traces in memory. Source requests, downloads and spend were zero. All real checks depend on the original source expiration. This replay covers two public-town cells and one retained initialization. Real member gaps, other locations and runs, physical handset use, and calibrated forecast skill remain outside the verified evidence. Actual provider release is unknown for the retained run.
