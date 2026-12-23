# Offline forecast timeline startup

Measured on 2026-12-23 for [#801](https://github.com/TusharSariya/advancedWeather/issues/801) and the [#751 integration](https://github.com/TusharSariya/advancedWeather/issues/751). The tests use the checkpointed local campaign and public-town views. Provider requests, provider bytes and spend were zero.

## Bottleneck and change

On the baseline, an instrumented first `/timeline` request spent 7.39 seconds constructing range records and 1.52 seconds in legacy coverage. JSON decoding accounted for 4.93 seconds across the request. The range catalogue read and verified thousands of complete projections, then rendered metadata and the two public-town point values. It also read many shared parent records.

The WeatherNext 3 range pass reads from one SQLite transaction and uses the JSON decoder already installed with FastAPI. The standard decoder also supports retained encodings such as UTF-16. One-time projection reads leave the bounded parent memo available for shared records. Payload and metadata checksums, retention rights, required parent reads and the native adapters still qualify the records. An in-memory catalogue is reusable only for the matching database and WAL signature and before the earliest tracked source expiry. The timeline applies each request's cutoff after retrieving the catalogue. Replacement, removal and expiry force fresh qualification.

## Results

| Measurement | Baseline | Updated |
|---|---:|---:|
| First direct timeline request | 7.838 s | 5.625 s |
| Three repeat direct requests | 1.271–1.305 s | 1.287–1.303 s |
| Three desktop startups | 7.422–8.011 s | 5.926–5.962 s |
| Three emulated phone startups | 7.422–7.471 s | 5.934–5.942 s |
| Timeline size | 1,794,332 bytes | 1,794,332 bytes |
| Timeline coverage | 3,759 records, 363 steps | 3,759 records, 363 steps |

The first request was 28% faster in the paired direct run. An earlier baseline run took 8.164 seconds. All six updated browser checks reached the Forecast time slider with zero external requests. Browser times measure from navigation and include response validation. Direct times measure handler execution and JSON serialization. These measurements use fresh processes with typical operating-system file caching and leave startup timing on slower hardware or under concurrent load unmeasured. Warm requests still take about 1.3 seconds, largely in the legacy catalogue, and the response size is unchanged.

The full timeline, all catalogue records containing town point values and the public-town WN3 wind profile matched byte for byte after sorting JSON keys and removing request-time timestamps and the profile's rolling expiry. Isolated SQLite fixtures verified cutoff changes, replacement under the same key, removal, parent expiry at the boundary and rejection of a corrupt parent payload after a successful warm read. Numeric decoding agreed for duplicate keys, nulls, signed zero, low and high floating-point limits, nonfinite values and UTF-16 inputs. Malformed JSON remained invalid. The retained directional check also matched public cloud samples against the original GRIB decode.

## Reproduce

Run from the repository root with the retained WAL-free stores and dependencies already present in the local uv cache. The browser command takes three independent measurements on desktop and three on an emulated phone. Each uses a new localhost server process, browser context and the existing eight-second slider timeout. It blocks external browser requests. The server probe forces immutable, read-only SQLite and blocks non-loopback socket connections and DNS resolution.

```sh
export PYTHONPATH=poc/map/server
export PLAYWRIGHT_MODULE="$(cd ../advancedWeather-M4 && pwd)/poc/map/web/node_modules/playwright-core/index.mjs"

offline() {
  uv run --offline --with fastapi --with httpx --with numpy --with uvicorn \
    --with numcodecs --with blosc2 --with eccodes --with google-crc32c "$@"
}

offline python -B -m poc.map.server.avalon.test_startup_probe compare
offline python -B -m poc.map.server.avalon.test_startup_probe profile
offline node poc/map/server/avalon/test_startup_browser.mjs
DIRECTION_RETAINED=1 offline python -B -m unittest \
  poc.map.server.avalon.test_range_cache \
  poc.map.server.avalon.test_timeline_index \
  poc.map.server.avalon.test_timeline_ui \
  poc.map.server.avalon.test_directional_profile
git diff --check
```

For a baseline, extract commit `873c727` using `git archive` into a temporary directory. Copy [the Python probe](../../../../../poc/map/server/avalon/test_startup_probe.py) and [browser probe](../../../../../poc/map/server/avalon/test_startup_browser.mjs) into its `poc/map/server/avalon/` directory. Run the same probe commands from that directory with the Playwright path set to the original installed module. Compare the locally printed digests and aggregate timings. The probes omit forecast values, provider identifiers and request URLs from output.
