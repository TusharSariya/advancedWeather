# Source selection and intake

Current release requirements follow [ADR 0002](../decisions/0002-provider-fidelity.md), accepted December 22, 2026. Verify capture, cache, interpretation, rendering and offline replay against provider records. Field observations, forecast skill studies and calibration of trip outcomes are optional research. Research proposals below retain their historical context and do not create release prerequisites. Required real source records, quality flags, provenance, privacy and cost controls still apply.

The [searchable CSV on GitHub](../research/sources.csv) lists provider links, fields, limits and recommended priority by goal. Several entries describe different products from the same provider. Local measurement plans have no remote endpoint.

| First question | Evidence | Intake check |
|---|---|---|
| What did the sky look like? | [Station coverage](../research/station-audit.csv), aviation observations, paired sky cameras | Check timestamp, available fields, sensor health and actual viewing direction. |
| What did we know before leaving? | [WeatherNext, HRDPS, GOES and Canadian astronomy products](../research/atmosphere.md) | Validate run readiness, visibility units, missing members, delivery latency and stale feeds. |
| Where should we look? | [Horizons, eclipse geometry and aurora guidance](../research/celestial.md) | Record observer altitude, time scale, refraction and forecast expiry. |
| Can we get there and see the target? | [Elevation, night lights and travel](../research/landscape.md) | Check actual pixel coverage, local obstructions, current access and road restrictions. |

To add a source to the Avalon archive, follow [the registry guide](adding-an-avalon-source.md).

## First handoffs

The [time contract](https://github.com/TusharSariya/advancedWeather/issues/16) defines what a replay can use. The [read budget](https://github.com/TusharSariya/advancedWeather/issues/14) bounds the cost of a weather request. The [coverage audit](https://github.com/TusharSariya/advancedWeather/issues/20) distinguishes a mapped area from actual usable elevation. Start these independently. In the first combined run, record selected source versions, bytes expected and coverage gaps against the same two site aliases.

## Before adopting a feed

1. Identify the provider, exact product and version, coverage, refresh cycle, archive and latency. Save a dated retrieval example with a redacted URL and expected response shape.
2. Map temporal and spatial metadata to the [snapshot record](../architecture.md). Specify units, quality flags, nulls, timeouts and stale-data behaviour.
3. Check terms for use, retention and sharing separately. Document required credits and whether a public fixture is allowed. Use synthetic test data if uncertain.
4. Estimate bytes read per region and time step, requests, transfer, retention and refresh frequency. For billed sources, define the budget and stop condition before running a collection.
5. Compare native records with stored, decoded and displayed values, including invalid and stale inputs. Verify offline replay. Record gaps and failures in the [experiment log](../experiments/README.md).

The [Google licensing guide](https://developers.google.com/weathernext/guides/disclaimers) distinguishes real-time and historical uses by valid time. Review the [terms](https://storage.googleapis.com/weathernext-public/terms-of-use.pdf) before publishing derived results. Keep restricted payloads and credentials out of public issues and attachments.
