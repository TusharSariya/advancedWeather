# Extended retained range

Issue #654 supplies grid_at(model, field, valid) and catalogue(anchor, cutoff, now). Models use hr and wn. Fields use cloud, low, mid, high, humidity, temperature, wind and precipitation. The catalogue returns the timeline_index structure. It pages the cache and validates retained source parents. The caller merges native B01 coverage separately. Runtime performs no acquisition.

The fixed replay anchor is December 22, 2026 at 22 UTC. Real WN3 total cloud and precipitation cover the preceding day through January 6 at 00 UTC. Prior forecast values remain forecast values. The newer December 22 precipitation adapter takes precedence. Cloud selects the latest retained initialization covering the instant. The authorized extension supplies hourly wind, temperature, humidity and cloud sublevels throughout that interval. Humidity from provider mean temperature and dew point is explicitly labelled as such and differs from the baseline mean of member humidities.

The bounded WN3 session used 32 requests. Each shard index and data range was paired with the response object generation and conditional reads, including content-range validation. Two earlier-run cloud and precipitation chunks corrected an initial offset selection. Other initially selected surface fields belong to December 20 at 18 UTC and are dated accordingly. They do not cover the requested past day. The historical cloud and precipitation run is December 21 at 18 UTC. ECCC used 32 reads for surface fields at leads 021–023 and 027–030, plus missing accumulation endpoints. All raw records remain private and use the shared ledger. Incremental monetary cost was zero.

Real probes at the start, anchor and final instant returned cloud and precipitation at both town cells. Western cells beyond the retained WN3 chunk remain masked. Cache corruption, expired parents and missing frames produce unavailable results. HRDPS retains its shorter horizon; unsupported sublevels remain unavailable.

Run the focused checks with PYTHONPATH=poc/map/server python3 -B -m unittest discover -s docs/experiments/map-first-review/prototype -p test_range_cache.py. The runtime environment needs ecCodes and NumPy for HRDPS fallback. Source acquisition scripts and private retained evidence are outside the repository.

The metadata index invalidates on SQLite or WAL identity, modification time or size changes. Selected frames still verify content and parents on every request. Catalogue expiry and decision cutoff are evaluated on each call. After the extension, a cold catalogue takes about 7 seconds locally and a repeat about 38 ms. Reducing cold construction below three seconds remains a performance limitation. HRDPS catalogue entries describe retained candidate frames and defer numerical qualification until selection. Native WN3 member temperature and humidity remain preferred at their three retained hours. The UI must merge their baseline metadata and native wind coverage.

A disconnected refresh replay reused 222 valid source records with transport configured to fail if called. The request ledger remained unchanged. Focused tests check corrupted cache failure, missing times, past cutoff, expired index records and current precipitation precedence. A repeated provider refresh beyond the original exhausted session is unavailable. Coverage inside the replay window includes 363 instants for each of the eight WN3 fields, 10 HRDPS surface instants and eight HRDPS precipitation intervals. These coverage counts do not claim that every model has the complete horizon.

## Coverage at the frozen replay anchor

There are 363 hourly instants from December 21, 2026 22 UTC through January 6, 2027 00 UTC, inclusive. Coverage below describes retained objects and the original adapters. The UI must combine the baseline entries explicitly. A finite-grid mask can still make individual cells unavailable within a cached hour.

| Model and field | First valid UTC | Last valid UTC | Retained hours | Missing hours within 363 |
|---|---|---|---|---|
| WN3 total cloud | Dec 21 22 | Jan 6 00 | 363 | 0 |
| WN3 precipitation | Dec 21 22 | Jan 6 00 | 363 | 0 |
| WN3 temperature | Dec 21 22 | Jan 6 00 | 363, with 3 native baseline hours preferred | 0 |
| WN3 humidity | Dec 21 22 | Jan 6 00 | 363, with 3 member-derived baseline hours preferred | 0 |
| WN3 wind | Dec 21 22 | Jan 6 00 | 363 | 0 |
| WN3 low, middle and high cloud | Dec 21 22 | Jan 6 00 | 363 each | 0 each |
| HRDPS temperature, humidity and wind | Dec 22 21 | Dec 23 06 | 10 each | 353 each |
| HRDPS precipitation | Dec 22 23 | Dec 23 06 | 8 | 355 |
| HRDPS total cloud | Dec 23 00 | Dec 23 03 | Baseline adapter exposes 4, outside this module’s catalogue | 359 |
| HRDPS cloud sublevels | unavailable | unavailable | 0 | Unsupported in this product |

The extension adds seven products: temperature, dew point, U, V and low/medium/high cloud. Each retained one December 21 18 UTC history block and eight December 22 00 UTC blocks. The seven sessions transferred 15,218,546 bytes in 126 requests total, with 18 requests maximum per product, generation-conditional reads, one MiB maximum per read, no retries and zero cost. All reads remained within the combined 128 MiB ceiling. Earlier December 20 captures remain preserved but the newer runs take precedence. No provider evidence was replaced with generated data.

Native temperature and mean-of-member humidity are preferred only at December 23 01–03 UTC. Other humidity frames derive RH from provider mean temperature and dew point over liquid water, within the stated temperature domain. Wind shows the magnitude and direction of the provider mean U/V vector. It is not the mean of member wind speeds. Native humidity returns safe constituent receipts; their maximum exactly matches its original receipt. Parent keys remain internal.

Real start, anchor and final frames were checked for all eight WN3 fields at St. John's and Whitbourne. Every probe had finite town values and correct run selection. Western cells outside the retained shard stay masked. The baseline HRDPS total cloud still contributes four hours separately, while HRDPS cloud sublevels are unsupported by this product.

## Failure evidence and remaining checks

Focused fixture tests exercise invalid timestamps, outside coverage, cache-integrity exceptions, early decision cutoffs and expired catalogue entries. Tests also verify newer precipitation precedence and stripping internal cache keys from returned provenance. Parent details expose only field, receipt and role. The private disconnected refresh exercise invoked cache acquisition for 222 valid captures with a transport function that raises if called, compared digests and confirmed no ledger change. This establishes the repeated-read case without credentials or network.

The actual transport windows completed within their approved request and byte limits. A subsequent disconnected harness extracted the actual operator get function through Python AST, bypassing all startup and provider configuration. Eight isolated temporary-cache and temporary-ledger cases passed. These covered successful reuse with no repeated transport, interrupted body transfer, incorrect byte range, changed generation, missing credentials before request, exhausted admission before connection, physically corrupted cached bytes and expiry. Failed acquisitions preserved a separate pre-existing valid capture and published no partial object. Fake HTTPS and fake authentication supplied all transport behavior. The live campaign ledger and credentials were never opened by the harness. These fixture results qualify controller failure behavior. The prototype suite now passes 25 tests, including a guard proving that non-native hours never trigger the expensive paired-member decoder. The isolated transport harness passes all eight cases. HRDPS missing hours and cold catalogue latency remain explicit limitations.
