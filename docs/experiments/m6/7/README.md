# M6.7 · Prove the full journey in the main app (Release Index)

December 23, 2026 · [Epic #824](https://github.com/TusharSariya/advancedWeather/issues/824) · Base commit: `6c5837fa4caf3d339899d8d5a7374d30e2a98888` (`origin/master`) · [V4 proposal](https://github.com/TusharSariya/advancedWeather/discussions/682#discussioncomment-20646269)

Cost ledger: **`$0.00 / $20.00` spent** across all M6 tasks and epics (**0** live provider requests, **0** live provider bytes, **0** external browser requests).

## Work packages

| Task | Issue | PR | Deliverable | Status |
|---|---|---|---|---|
| M6.7.1 · Verify a real observing trip and a distant event | [#849](https://github.com/TusharSariya/advancedWeather/issues/849) | `#881` (`2a65bcf`) | [Report](1/README.md) · `m6_trip_verification.py`, `test_m6_trip_verification.py`, `test_m6_trip_verification_browser.mjs` | Merged on `origin/master` |
| M6.7.2 · Test phone, desktop, privacy and offline replay | [#850](https://github.com/TusharSariya/advancedWeather/issues/850) | `#883` (`6c5837f`) | [Report](2/README.md) · `test_m6_device_privacy_offline_browser.mjs` + 5 CSS overflow/stacking fixes | Merged on `origin/master` |
| M6.7.3 · Publish the M6 walkthrough and release evidence | [#851](https://github.com/TusharSariya/advancedWeather/issues/851) | Draft PR | [Walkthrough & release evidence](3/README.md) + `test_m6_release_evidence.py` | Ready for release review |

## Milestone 6 epic index

| Epic | Issue | Title | Report / Evidence | Spend |
|---|---|---|---|---:|
| M6.1 | [#817](https://github.com/TusharSariya/advancedWeather/issues/817) | Select an event and carry one plan through Avalon | [M6.1 report](../1/README.md) ([1.1](../1/1/README.md), [1.2](../1/2/README.md), [1.3](../1/3/README.md)) | `$0.00` |
| M6.2 | [#818](https://github.com/TusharSariya/advancedWeather/issues/818) | Discover real future events across all observing classes | [M6.2 report](../2/README.md) ([2.1](../2/1/README.md), [2.2](../2/2/README.md), [2.3](../2/3/README.md), [2.4](../2/4/README.md), [2.5](../2/5/README.md), [2.6](../2/6/README.md)) | `$0.00` |
| M6.3 | [#819](https://github.com/TusharSariya/advancedWeather/issues/819) | Refresh weather only for the selected plan | [M6.3 report](../3/README.md) ([3.1](../3/1/README.md), [3.2](../3/2/README.md), [3.3](../3/3/README.md), [3.4](../3/4/README.md)) | `$0.00` |
| M6.4 | [#820](https://github.com/TusharSariya/advancedWeather/issues/820) | Compare reachable observing locations | [M6.4 report](../4/README.md) ([4.1](../4/1/README.md), [4.2](../4/2/README.md), [4.3](../4/3/README.md), [4.4](../4/4/README.md)) | `$0.00` |
| M6.5 | [#821](https://github.com/TusharSariya/advancedWeather/issues/821) | Drive V4 trip decisions from live plan inputs | [5.1](../5/1/README.md), [5.2](../5/2/README.md), [5.3](../5/3/README.md), [5.4](../5/4/README.md), [5.5](../5/5/README.md) | `$0.00` |
| M6.6 | [#823](https://github.com/TusharSariya/advancedWeather/issues/823) | Integrate event planning into the main Avalon UI | [M6.6 report](../6/README.md) ([6.1](../6/1/README.md), [6.2](../6/2/README.md), [6.3](../6/3/README.md)) | `$0.00` |
| M6.7 | [#824](https://github.com/TusharSariya/advancedWeather/issues/824) | Prove the full journey in the main app | This index ([7.1](1/README.md), [7.2](2/README.md), [7.3](3/README.md)) | `$0.00` |

*(Note: Epic M6.5 has task-level reports `5/1`–`5/5` without a separate `5/README.md`; all 5 modules are covered directly in the M6.7.1, M6.7.3, and clean-checkout Python runs.)*

## Epic `#824` acceptance checks (honest release review)

| Acceptance check | Evidence | Status |
|---|---|---|
| Full journey verified in Avalon from real retained records through Design A (`#trip-map-explainer`, Trip hidden), distant eclipse, and expired aurora | [M6.7.1](1/README.md) · `m6_trip_verification --require-retained` exit `0` (`3` immutable stores, `0` blocked network attempts) · `test_m6_trip_verification_browser.mjs` (`3/3` passed) | **Pass (with honest V4 `abstain` — see open gates)** |
| Phone (`320×680`), desktop (`1366×826`), keyboard, privacy (`0` coordinate leaks), and warm offline restart + stale/missing gap replay | [M6.7.2](2/README.md) · `test_m6_device_privacy_offline_browser.mjs` (`4/4` passed) · all 7 sequential browser suites (`22/22` passed, `111.7 s`) | **Pass** |
| Clean-checkout verification, V4 `#751`/`#739` replay parity, `$0.00 / $20.00` cost ledger, and walkthrough | [M6.7.3](3/README.md) · `231/231` core Python + `4/4` release-evidence check, `57/57` JS unit, `22/22` browser, `8/8` repo preflight, `v4_replay --require-retained` exit `0` | **Pass** |
| Provider and simulated evidence separated; zero uncalibrated probability claims; missing release gates kept explicitly open (ADR 0002) | [M6.7.3 §2.1 & §6](3/README.md) — `uncalibrated-withheld`; `planets` & `moon_dark_sky` retained; `aurora` retained expired only; `eclipse`, `meteor_shower`, `deep_sky`, `custom`, `comet`, `occultation`, `satellite_pass` remain incomplete / simulation-only; public night access, continuous HRDEM horizon, `#738` full polyline, live WeatherNext/HRDPS transports, and directional optics remain **OPEN** | **Open release gates explicitly preserved** |

## Related decisions

- [ADR 0001 · Forecast availability](../../../decisions/0001-forecast-availability.md)
- [ADR 0002 · Verify faithful provider data display](../../../decisions/0002-provider-fidelity.md)
- [PRD 0001 · Observing trip](../../../prd/0001-observing-trip.md)
- [RFC 0001 · Replay](../../../rfc/0001-replay.md)
- [Pinned M5 `#751` / `#739` replay](../../m5/v4/replay/README.md)
