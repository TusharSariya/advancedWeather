# V4 observer settings

Verified offline on 2026-12-23 for [#748](https://github.com/TusharSariya/advancedWeather/issues/748). All results below use synthetic trips. Provider requests, provider bytes and spend were zero.

## Trip replay handoff

Call `mountV4Settings(container, {onChange, storage})` in the Trip view. Call `getState()` on the returned component for the initial state and `destroy()` to remove the form. Apply sends a detached, validated settings record to the synchronous `onChange(next)` callback. The host can rerun the entire pinned plan library there, including plans previously dominated or excluded. Keep the full candidate and scenario library available across edits. Location, schedules with absolute timestamps, route evidence and source refreshes belong to the Trip host. [Settings module](../../../../../poc/map/server/avalon/v4_settings.mjs)

Version 1 uses browser local storage under `avalon.trip.v4.settings`. An injected Storage-compatible object can substitute for browser storage. A malformed or unknown record loads the defaults and shows a status. If storage is blocked, applied state remains available in memory for the lifetime of the form. `defaultV4Settings()` and `validateV4Settings(input)` return independent records. The schema accepts only the fields below and uses stable ordering for model IDs. It contains no origin, site, route, free text, or forecast payload. The component has no provider, browser location or network dependencies.

| Settings | Replay binding |
|---|---|
| `timing.mode`, `minimumContinuousSeconds`, `maxOutboundDriveSeconds` | Choose continuous recording or scheduled exposure and pass the positive uninterrupted duration in seconds. Apply the outbound cap in seconds as a hard limit. The host supplies the dated event, actual exposure start or trigger and return deadline. [Exposure replay](../exposures/README.md) |
| `preferences.preferredDriveHours`, `prices`, `switchHurdle` | Pass the preferred round-trip hours as `preferred_drive`. With prices, create `Prices(preferred_drive, drive, excess, wait, regret)`. The rates are quality units per respective hour, or per unit of quality regret. A null price record selects trade-offs without priced utility. Apply the hurdle separately as `switch_hurdle`, in quality units. [Paired utility](../margins/README.md) |
| `preferences.legacySensitivity` | Pass `strictness`, `goalMinutes` and `delayWeight` to the cloud-power sensitivity scorer. For its ranking adapter use `prices.drive` as `hourlyEffort`, `prices.regret` as `regretWeight` and copy the hard outbound cap from timing. This score is for synthetic session sensitivity. [Cached ranking](../../../trip-preferences/ranking/README.md) |
| `assumptions.pathModels` | Include the selected synthetic cases in the structural comparison. The four IDs are `stationary`, `advected`, `advected-wide` and `strips`. The wide option shares the moving-tile path model with a larger width. The host defines and reports the pinned parameters for each case, marks selected but uncovered cases unresolved, and scopes any conclusion to the case set it actually checked. [Regional paths](../paths/README.md) |

## Offline acceptance

Run from repository root with Node, a locally installed Playwright Core and existing Chromium or Chrome. The command below uses the existing adjacent M4 checkout and local Chrome. The browser test fulfills every fixture module from disk through Playwright and aborts unexpected requests.

```sh
CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  PLAYWRIGHT_MODULE=../advancedWeather-M4/poc/map/web/node_modules/playwright-core/index.mjs \
  node --test poc/map/server/avalon/test_v4_settings{,_browser}.mjs
node --test poc/map/server/avalon/test_trip_{limits,quality,ranking}.mjs
python3 -B -m unittest poc.map.server.avalon.test_v4_margins
git diff --check
```

- Five settings tests passed. A keyboard edit from strictness 1 to 5 changed the cached winner from the 20-minute cloudy site to the previously dominated 12-minute clear site. Reducing the outbound cap to 30 minutes excluded both 60-minute drives. Restoring the cap brought the clear site back. No requests occurred during the edits. A reload recovered the settings and repeated the result.
- Touch controls in a 390-pixel emulated mobile viewport applied the scheduled mode, prices, hurdle and a separate model selection without horizontal overflow. Clearing every model showed a live-region error and focused the first model. That invalid edit neither reranked nor overwrote the previous settings. Inspection found one storage key with only the versioned allowed fields.
- Malformed versions, unknown fields and model IDs, invalid values, and duplicate or empty model selections were rejected. Unavailable storage still allowed valid settings to be applied in memory.
- The 28 existing JavaScript trip tests and nine paired-margin Python tests passed.

The browser fixture wires the actual cached sensitivity ranker. It checks the v4 settings values and persistence independently of the Python margin calculation. Trip view wiring, combined end-to-end v4 replay, real provider validation and assistive technology or physical phone testing remain open.
