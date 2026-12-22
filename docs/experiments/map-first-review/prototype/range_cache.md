# Extended retained range

Issue #654 supplies grid_at(model, field, valid) and catalogue(anchor, cutoff, now). Models use hr and wn. Fields use cloud, humidity, temperature, wind and precipitation. The catalogue returns the timeline_index structure. It pages the cache and validates retained source parents. The caller merges native B01 coverage separately. Runtime performs no acquisition.

The fixed replay anchor is December 22, 2026 at 22 UTC. Real WN3 total cloud and precipitation cover the preceding day through January 6 at 00 UTC. Prior forecast values remain forecast values. The newer December 22 precipitation adapter takes precedence. Cloud selects the latest retained initialization covering the instant. Surface wind, temperature and humidity remain incomplete outside retained hours. Humidity from provider mean temperature and dew point is explicitly labelled as such and differs from the baseline mean of member humidities.

The bounded WN3 session used 32 requests. Each shard index and data range was paired with the response object generation and conditional reads, including content-range validation. Two earlier-run cloud and precipitation chunks corrected an initial offset selection. Other initially selected surface fields belong to December 20 at 18 UTC and are dated accordingly. They do not cover the requested past day. The historical cloud and precipitation run is December 21 at 18 UTC. ECCC used 32 reads for surface fields at leads 021–023 and 027–030, plus missing accumulation endpoints. All raw records remain private and use the shared ledger. Incremental monetary cost was zero.

Real probes at the start, anchor and final instant returned cloud and precipitation at both town cells. Western cells beyond the retained WN3 chunk remain masked. Cache corruption, expired parents and missing frames produce unavailable results. Complete coverage for every weather field remains an open acceptance item.

Run the focused checks with PYTHONPATH=poc/map/server python3 -B -m unittest discover -s docs/experiments/map-first-review/prototype -p test_range_cache.py. The runtime environment needs ecCodes and NumPy for HRDPS fallback. Source acquisition scripts and private retained evidence are outside the repository.

The metadata index invalidates on SQLite or WAL identity, modification time or size changes. Selected frames still verify content and parents on every request. Catalogue expiry and decision cutoff are evaluated on each call. A cold catalogue takes about 2.5 seconds locally and a repeat about 13 ms. HRDPS catalogue entries describe retained candidate frames and defer numerical qualification until selection. Native WN3 member temperature and humidity remain preferred at their three retained hours. The UI must merge their baseline metadata and native wind coverage.

A disconnected refresh replay reused 96 valid source records with transport configured to fail if called. The request ledger remained unchanged. Focused tests check corrupted cache failure, missing times, past cutoff, expired index records and current precipitation precedence. A repeated provider refresh beyond the original exhausted session is unavailable. Coverage inside the replay window includes 363 WN3 cloud and precipitation instants, 21 prior-run surface instants before the three native baseline hours, 10 HRDPS surface instants and eight HRDPS precipitation intervals. These coverage counts do not claim that every model has the complete horizon.

## Coverage at the frozen replay anchor

There are 363 hourly instants from December 21, 2026 22 UTC through January 6, 2027 00 UTC, inclusive. Coverage below describes retained objects and the original adapters. The UI must combine the baseline entries explicitly. A finite-grid mask can still make individual cells unavailable within a cached hour.

| Model and field | First valid UTC | Last valid UTC | Retained hours | Missing hours within 363 |
|---|---|---|---|---|
| WN3 total cloud | Dec 21 22 | Jan 6 00 | 363 | 0 |
| WN3 precipitation | Dec 21 22 | Jan 6 00 | 363 | 0 |
| WN3 temperature | Dec 21 22 | Dec 23 03 | 24 including 3 native baseline hours | 339 |
| WN3 humidity | Dec 21 22 | Dec 23 03 | 24 including 3 member-derived baseline hours | 339 |
| WN3 wind | Dec 21 22 | Dec 23 03 | 24 including 3 vector baseline hours | 339 |
| WN3 low, middle and high cloud | Dec 23 00 | Dec 23 03 | Baseline adapter exposes 4 each, outside this module’s catalogue | 359 each |
| HRDPS temperature, humidity and wind | Dec 22 21 | Dec 23 06 | 10 each | 353 each |
| HRDPS precipitation | Dec 22 23 | Dec 23 06 | 8 | 355 |
| HRDPS total cloud | Dec 23 00 | Dec 23 03 | Baseline adapter exposes 4, outside this module’s catalogue | 359 |
| HRDPS cloud sublevels | unavailable | unavailable | 0 | Unsupported in this product |

The 21 earlier WN3 surface hours use a December 20 18 UTC run and end December 22 18 UTC. The three native baseline hours use December 22 00 UTC and end December 23 03 UTC. The four intervening hours are gaps. Native wind baseline metadata must also be merged by the consumer. The current WN3 precipitation run takes precedence over the older run where both exist.

## Failure evidence and remaining checks

Focused fixture tests exercise invalid timestamps, outside coverage, cache-integrity exceptions, early decision cutoffs and expired catalogue entries. Tests also verify newer precipitation precedence and stripping internal cache keys from returned provenance. Parent details expose only field, receipt and role. The private disconnected refresh exercise invoked cache acquisition for 96 valid captures with a transport function that raises if called, compared digests and confirmed no ledger change. This establishes the repeated-read case without credentials or network.

The actual transport windows completed within their approved request and byte limits. A subsequent disconnected harness extracted the actual operator get function through Python AST, bypassing all startup and provider configuration. Eight isolated temporary-cache and temporary-ledger cases passed. These covered successful reuse with no repeated transport, interrupted body transfer, incorrect byte range, changed generation, missing credentials before request, exhausted admission before connection, physically corrupted cached bytes and expiry. Failed acquisitions preserved a separate pre-existing valid capture and published no partial object. Fake HTTPS and fake authentication supplied all transport behavior. The live campaign ledger and credentials were never opened by the harness. These fixture results qualify controller failure behavior. Full-field coverage still keeps combined acceptance incomplete.
